"""Moves a work item along the pinned workflow, one step at a time.

A work item starts on the contract tag and commit it is pinned to and finishes on them. A skill
step becomes a Paperclip issue assigned to the agent the ledger shows hired into the step's role
on the programme (the role comes from the role card that holds the skill, read from the meta repo
at the programme's commit); anything else is refused and the refusal is recorded. A gate or an
external action is never started: it is named with its decider or owner and waits for them. A
result is checked against what the node must produce, the artifacts are attached to the work
item, and only then does the item move along the outcome the workflow defines. Mandate compares
typed facts here; it judges nothing.
"""

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import yaml
from injector import inject
from pydantic import ValidationError

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_from_meta_service import (
    RepositoryAccess,
    RepositoryAccessError,
)
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeNotReadyError,
    ProgrammeReadinessService,
)
from src.business_services.roles.role_service import RoleService
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.issue_copies.issue_copy_rules import state_for_node
from src.engine.workflows.step_rules import (
    StepRefusedError,
    artifact_path,
    assign_node,
    check_produced,
    first_node,
    next_node,
    require_same_pin,
)
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.contract_models import PinnedContract, WorkflowNodeType
from src.models.issue_copy_models import IssueCopyItem, IssueStateType
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.paperclip_models import NewIssue
from src.models.programme_models import Programme, ReadinessReport
from src.models.role_models import RoleCard
from src.models.signoff_models import MANDATE_ACTOR
from src.models.step_models import (
    ArtifactCheck,
    ArtifactKindType,
    StepResultInput,
    StopRequest,
    WorkItemPin,
)
from src.models.work_item_models import (
    NewWorkItemArtifact,
    WorkItemRecord,
    WorkItemStart,
    WorkItemStateType,
    WorkItemStop,
)
from src.models.workflow_activity_models import StepFinished, StepOpened, WorkItemStarted

ROLE_CARD_PATH = "config/roles/{role}.yaml"
ASSIGNMENT_ROLE = "step-assignment"
RESUME_ROLE = "step-resume"
RESUMED_OPTION = "resumed"
ASSIGN_OPTION = "assign"
REFUSE_OPTION = "refuse"
_WORKFLOW_VERSION = "step-engine/1"
_ROLE_CARD_EVIDENCE = "role-card"
_AGENT_EVIDENCE = "assigned-agent"
ISSUE_EVIDENCE = "assigned-issue"


@dataclass(frozen=True)
class StepWiring:
    """What the engine is told besides its services: the stamp on every ledger entry it writes and
    the people whose hiring decisions count."""

    stamp: VersionStamp
    holders: frozenset[str]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _pin(record: WorkItemRecord) -> WorkItemPin:
    return WorkItemPin(tag=record.contract_tag, commit=record.contract_commit)


def step_key(node: str, visit: int) -> str:
    """The idempotency step name of one visit of a node, so a loop makes a new issue each time."""
    return f"{node}:{visit}"


class StepRunnerService(BaseBusinessService):
    """Starts work items, opens their steps for the right role agent and moves them on."""

    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        postgres: PostgresService,
        items: WorkItemRepository,
        readiness: ProgrammeReadinessService,
        repositories: RepositoryAccess,
        roles: RoleService,
        ledger: LedgerAppendService,
        wiring: StepWiring,
        issue_copies: IssueCopyService | None = None,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._postgres = postgres
        self._items = items
        self._readiness = readiness
        self._repositories = repositories
        self._roles = roles
        self._ledger = ledger
        self._wiring = wiring
        self._issue_copies = issue_copies

    async def start_work_item(
        self, programme: Programme, work_item_id: UUID, entrypoint: str
    ) -> WorkItemStarted:
        """Pin the work item to the contract's tag and the commit it resolves to now, and name its
        first node. Nothing starts unless the programme is ready (every readiness check, including
        Mandate's agent limits) and the refusal says why in the ledger. Starting twice is one start;
        a moved tag is refused."""
        report = await self._readiness.check(programme)
        if not report.ready:
            failure = ProgrammeNotReadyError(report)
            await self._record_decision(
                f"{work_item_id}:start", REFUSE_OPTION, failure.message, (), REFUSE_OPTION
            )
            raise failure
        pinned = await self._readiness.pinned_contract(programme)
        current = WorkItemPin(tag=pinned.ref, commit=pinned.commit)
        async with self._postgres.transaction() as session:
            existing = await self._items.get(session, work_item_id)
            if existing is None:
                await self._items.start(
                    session,
                    WorkItemStart(
                        work_item_id=work_item_id,
                        contract_tag=current.tag,
                        contract_commit=current.commit,
                    ),
                )
            else:
                require_same_pin(_pin(existing), current)
                _require_running(existing)
        await self._mirror(programme, pinned, work_item_id, IssueStateType.PLANNED)
        return WorkItemStarted(node=first_node(pinned.workflow, entrypoint), pin=current)

    async def resume_work_item(
        self, programme: Programme, work_item_id: UUID, node: str
    ) -> WorkItemStarted:
        """Carry a started item on at a node after a gate was decided. The same readiness check as
        a start applies, and the item must be running and on the pin it started on; a refusal is
        recorded and nothing is opened. Resuming twice at one node is one resume."""
        report = await self._readiness.check(programme)
        if not report.ready:
            failure = ProgrammeNotReadyError(report)
            await self._record_decision(
                f"{work_item_id}:resume:{node}", REFUSE_OPTION, failure.message, (), REFUSE_OPTION
            )
            raise failure
        pinned = await self._running(programme, work_item_id)
        if node not in pinned.workflow.nodes:
            raise StepRefusedError(f"{node} is not a node of the pinned workflow")
        return WorkItemStarted(
            node=node,
            pin=WorkItemPin(tag=pinned.ref, commit=pinned.commit),
            visits=await self._recorded_visits(work_item_id, tuple(pinned.workflow.nodes)),
        )

    async def _recorded_visits(self, work_item_id: UUID, nodes: tuple[str, ...]) -> dict[str, int]:
        """For each node, how many visits the ledger shows were assigned. A resumed run counts
        on from these, so any node it reaches opens a new visit (a new issue), never an earlier
        one, whichever node it is."""
        visits: dict[str, int] = {}
        for node in nodes:
            count = 0
            while True:
                record = await self._ledger.latest_decision_record(
                    MANDATE_ACTOR, ASSIGNMENT_ROLE, f"{work_item_id}:{step_key(node, count + 1)}"
                )
                if record is None or not record.choice.startswith(f"{ASSIGN_OPTION}:"):
                    break
                count += 1
            if count:
                visits[node] = count
        return visits

    async def was_resumed(self, run_name: str) -> bool:
        """Whether the run a gate decision started has opened its next step."""
        record = await self._ledger.latest_decision_record(MANDATE_ACTOR, RESUME_ROLE, run_name)
        return record is not None and record.choice == RESUMED_OPTION

    async def node_after_gate(
        self, programme: Programme, work_item_id: UUID, gate: str, outcome: str, decision: str
    ) -> str | None:
        """The node a decided gate leads to for this outcome. A node that is not a gate, an outcome
        the gate does not define, or an item that is not running moves nothing: the cause is
        recorded once under the decision and None comes back."""
        target = f"{work_item_id}:{gate}:{decision}:resume"
        try:
            pinned = await self._running(programme, work_item_id)
            definition = pinned.workflow.nodes.get(gate)
            if definition is None or definition.type is not WorkflowNodeType.GATE:
                raise StepRefusedError(f"{gate} is not a gate of the pinned workflow")
            return next_node(pinned.workflow, gate, outcome)
        except StepRefusedError as error:
            await self._record_decision(
                target, REFUSE_OPTION, f"{outcome} moves nothing: {error}", (), REFUSE_OPTION
            )
            return None

    async def open_step(
        self,
        programme: Programme,
        work_item_id: UUID,
        node: str,
        visit: int,
        resume_run: str | None = None,
    ) -> StepOpened:
        """Give the node to its holder (see _open_step), then show the item's new state on its
        issue copy. The run a gate decision started is recorded as resumed once its first step is
        open, so a run that failed before that leaves nothing and the decision is tried again."""
        opened = await self._open_step(programme, work_item_id, node, visit)
        if resume_run is not None:
            await self._record_decision(
                resume_run,
                RESUMED_OPTION,
                f"{node} visit {visit} opened for work item {work_item_id}",
                (),
                RESUMED_OPTION,
                RESUME_ROLE,
            )
        pinned = await self._readiness.pinned_contract(programme)
        state = state_for_node(pinned.workflow.nodes[node].type)
        await self._mirror(programme, pinned, work_item_id, state)
        return opened

    async def _open_step(
        self, programme: Programme, work_item_id: UUID, node: str, visit: int
    ) -> StepOpened:
        """A skill step becomes a Paperclip issue assigned to the role's hired agent, with the
        assignment recorded first; a gate or an action is only named."""
        pinned = await self._running(programme, work_item_id)
        definition = pinned.workflow.nodes.get(node)
        if definition is None:
            raise StepRefusedError(f"{node} is not a node of the pinned workflow")
        skills: dict[str, tuple[str, ...]] = {}
        cards: dict[str, RoleCard] = {}
        if definition.type is WorkflowNodeType.SKILL:
            cards = await self._role_cards(programme, pinned)
            skills = {role: card.skills for role, card in cards.items()}
        assignment = assign_node(pinned.workflow, node, skills)
        if not assignment.starts_automatically or assignment.holder is None:
            return StepOpened(
                node=node,
                handler=assignment.handler,
                holder=assignment.holder,
                issue_id=None,
                agent_id=None,
                automatic=False,
            )
        step = step_key(node, visit)
        await self._require_agent_limits(work_item_id, step)
        card = cards[assignment.holder]
        agent_id = await self._hired_agent(programme, work_item_id, step, card)
        run = await self._paperclip.open_run(str(work_item_id), step)
        issue = await self._paperclip.create_issue(
            run,
            str(work_item_id),
            step,
            NewIssue(
                title=f"{node} visit {visit} for work item {work_item_id}"[:240],
                description=_step_description(pinned, work_item_id, node, visit, assignment.holder),
            ),
        )
        # The issue exists but is unassigned: the assignment is recorded, with the issue it is
        # made on, before Paperclip is told.
        await self._record(
            f"{work_item_id}:{step}",
            f"{assignment.node} goes to {agent_id} hired as {card.role}",
            card,
            agent_id,
            issue.id,
        )
        await self._paperclip.assign_issue(
            run, str(work_item_id), f"{step}@{agent_id}", issue.id, agent_id
        )
        return StepOpened(
            node=node,
            handler=assignment.handler,
            holder=assignment.holder,
            issue_id=issue.id,
            agent_id=agent_id,
            automatic=True,
        )

    async def _require_agent_limits(self, work_item_id: UUID, step: str) -> None:
        """Mandate's permission set can drift after an item started: every step that is about to
        be assigned checks it again, and a failure refuses the step and records why."""
        failures = await self._readiness.mandate_agent_limits()
        if not failures:
            return
        report = ReadinessReport(failures=tuple(failures))
        refusal = ProgrammeNotReadyError(report)
        await self._record_decision(
            f"{work_item_id}:{step}:permissions", REFUSE_OPTION, refusal.message, (), REFUSE_OPTION
        )
        raise refusal

    async def finish_step(
        self, programme: Programme, work_item_id: UUID, visit: int, result: StepResultInput
    ) -> StepFinished:
        """Check a step's result and move along its outcome.

        An outcome the node does not define is refused. Artifacts that are absent or fail their
        schema count as missing and keep the item where it is; the ones that are there are
        attached to the work item with their author and the contract version. A result is taken
        only from the agent the ledger shows this step was assigned to, on that step's own issue;
        anyone else's is refused and the refusal recorded.
        """
        pinned = await self._running(programme, work_item_id)
        refusal = await self._author_refusal(work_item_id, visit, result)
        if refusal is not None:
            await self._record_decision(
                f"{work_item_id}:{step_key(result.node, visit)}:result",
                REFUSE_OPTION,
                refusal,
                (),
                REFUSE_OPTION,
            )
            return StepFinished(missing=(), refused=refusal, next_node=None)
        try:
            target = next_node(pinned.workflow, result.node, result.outcome)
            report = check_produced(
                pinned.workflow,
                pinned.contract,
                result.node,
                str(work_item_id),
                result.paths_found,
                result.paths_failing_schema,
                result.pull_requests,
                result.decision_recorded,
            )
        except StepRefusedError as error:
            return StepFinished(missing=(), refused=str(error), next_node=None)
        await self._attach(work_item_id, pinned, result, report.checks)
        if report.missing:
            return StepFinished(missing=report.missing, refused=None, next_node=None)
        await self._mirror(
            programme, pinned, work_item_id, state_for_node(pinned.workflow.nodes[target].type)
        )
        return StepFinished(missing=(), refused=None, next_node=target)

    async def stop_work_item(self, stop: WorkItemStop) -> bool:
        """Stop the work item cleanly with its reason and who stopped it; False when it is
        unknown or already stopped."""
        async with self._postgres.transaction() as session:
            return await self._items.stop(session, stop)

    async def stop_for(
        self, programme: Programme, work_item_id: UUID, request: StopRequest
    ) -> bool:
        """Stop the item and show it stopped on its issue copy. A retry after a failed mirror
        finds the item already stopped and still mirrors it."""
        stopped = await self.stop_work_item(
            WorkItemStop(
                work_item_id=work_item_id, reason=request.reason, stopped_by=request.stopped_by
            )
        )
        async with self._postgres.get_session() as session:
            record = await self._items.get(session, work_item_id)
        if record is not None and record.state is WorkItemStateType.STOPPED:
            pinned = await self._readiness.pinned_contract(programme)
            await self._mirror(programme, pinned, work_item_id, IssueStateType.STOPPED)
        return stopped

    async def _mirror(
        self,
        programme: Programme,
        pinned: PinnedContract,
        work_item_id: UUID,
        state: IssueStateType,
    ) -> None:
        """One-way: the work item's issue copy shows the state the engine derived. What the copy
        shows is a function of the programme, the item and its state, nothing read from GitHub."""
        if self._issue_copies is None:
            return
        await self._issue_copies.sync(
            programme,
            pinned,
            IssueCopyItem(
                initiative=programme.config.programme_slug,
                item_id=str(work_item_id),
                title=f"Work item {work_item_id}",
                state=state,
            ),
        )

    # Reads and checks.

    async def _author_refusal(
        self, work_item_id: UUID, visit: int, result: StepResultInput
    ) -> str | None:
        """Why this result is not from the step's assigned agent on the step's own issue, or None."""
        step = step_key(result.node, visit)
        record = await self._ledger.latest_decision_record(
            MANDATE_ACTOR, ASSIGNMENT_ROLE, f"{work_item_id}:{step}"
        )
        agents = (
            [e.reference for e in record.evidence if e.kind == _AGENT_EVIDENCE] if record else []
        )
        if len(agents) != 1:
            return f"{step} was never assigned to an agent"
        issue = await self._paperclip.get_issue(result.issue_id)
        if f"Work item: {work_item_id}" not in (issue.description or "") or (
            f"Step: {result.node} visit {visit} " not in (issue.description or "")
        ):
            return f"issue {result.issue_id} is not the issue of {step}"
        if result.author != agents[0] or issue.assignee_agent_id != agents[0]:
            return f"{step} was assigned to {agents[0]}, not to {result.author}"
        return None

    async def _running(self, programme: Programme, work_item_id: UUID) -> PinnedContract:
        """The contract the item is pinned to, once the item is known, running and unmoved."""
        async with self._postgres.get_session() as session:
            record = await self._items.get(session, work_item_id)
        if record is None:
            raise StepRefusedError(f"work item {work_item_id} was never started")
        _require_running(record)
        pinned = await self._readiness.pinned_contract(programme)
        require_same_pin(_pin(record), WorkItemPin(tag=pinned.ref, commit=pinned.commit))
        return pinned

    async def _role_cards(
        self, programme: Programme, pinned: PinnedContract
    ) -> dict[str, RoleCard]:
        """The role cards of the contract's roles, read from the meta repo at the programme's
        commit. A card that is missing or invalid is refused: no role is guessed."""
        roles = sorted({*pinned.contract.roles.core, *pinned.contract.roles.deciders})
        texts = await asyncio.gather(*(self._card_text(programme, role) for role in roles))
        cards: dict[str, RoleCard] = {}
        for role, text in zip(roles, texts, strict=True):
            try:
                card = RoleCard.model_validate(yaml.safe_load(text))
            except (yaml.YAMLError, ValidationError) as error:
                raise StepRefusedError(f"the role card for {role} is not valid: {error}") from error
            if card.role != role:
                raise StepRefusedError(f"the card at {role}.yaml is for {card.role}")
            cards[role] = card
        return cards

    async def _card_text(self, programme: Programme, role: str) -> str:
        try:
            return await self._repositories.read_file(
                programme.config.meta_repo,
                ROLE_CARD_PATH.format(role=role),
                programme.meta_commit,
            )
        except RepositoryAccessError as error:
            raise StepRefusedError(f"the role card for {role} cannot be read: {error}") from error

    async def _hired_agent(
        self,
        programme: Programme,
        work_item_id: UUID,
        step: str,
        card: RoleCard,
    ) -> str:
        """The one agent the ledger shows hired into this role on this programme, on this card.
        Anyone else is refused and the refusal is recorded."""
        role = card.role
        slug = programme.config.programme_slug
        hired = [
            a.agent_id
            for a in await self._roles.assignments(self._wiring.holders)
            if a.programme == slug and a.role == role and a.card_digest == card.digest()
        ]
        target = f"{work_item_id}:{step}"
        if len(hired) != 1:
            cause = (
                f"no agent is hired as {role} on {slug} on this role card"
                if not hired
                else f"more than one agent is hired as {role} on {slug}: {', '.join(sorted(hired))}"
            )
            await self._record(target, cause, card, None, None)
            raise StepRefusedError(cause)
        return hired[0]

    async def _record(
        self, target: str, reason: str, card: RoleCard, agent_id: str | None, issue_id: str | None
    ) -> None:
        evidence = [
            EvidenceReference(
                kind=_ROLE_CARD_EVIDENCE,
                reference=f"{card.role}@v{card.version}",
                digest=card.digest(),
            )
        ]
        if agent_id is not None:
            evidence.append(
                EvidenceReference(
                    kind=_AGENT_EVIDENCE, reference=agent_id, digest=_sha256(agent_id)
                )
            )
        if issue_id is not None:
            evidence.append(
                EvidenceReference(kind=ISSUE_EVIDENCE, reference=issue_id, digest=_sha256(issue_id))
            )
        chosen = REFUSE_OPTION if agent_id is None else f"{ASSIGN_OPTION}:{agent_id}"
        await self._record_decision(target, chosen, reason, tuple(evidence), chosen)

    async def _record_decision(
        self,
        target: str,
        choice: str,
        reason: str,
        evidence: tuple[EvidenceReference, ...],
        offered: str,
        role: str = ASSIGNMENT_ROLE,
    ) -> None:
        """Record a typed rule's decision once; a changed choice for the target is a correction."""
        options = {REFUSE_OPTION, offered, choice}
        await self._ledger.record_decision_once(
            DecisionRecord(
                actor=MANDATE_ACTOR,
                role=role,
                rung=RungType.L0,
                options_offered=tuple(
                    DecisionOption(option_id=option, description="A step decision")
                    for option in sorted(options)
                ),
                choice=choice,
                reasons=(reason,),
                evidence=evidence,
                target_version=target,
                workflow_version=_WORKFLOW_VERSION,
                model_version="typed-rule",
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
            f"the decision on {target} changed",
        )

    async def _attach(
        self,
        work_item_id: UUID,
        pinned: PinnedContract,
        result: StepResultInput,
        checks: tuple[ArtifactCheck, ...],
    ) -> None:
        """Attach each artifact that is there, once, with its author and the contract version."""
        async with self._postgres.transaction() as session:
            have = {
                (a.artifact_name, a.path, a.author, a.schema_valid)
                for a in await self._items.artifacts(session, work_item_id)
            }
            for check in checks:
                if not check.present:
                    continue
                path = _attached_path(check, work_item_id, result)
                if (check.artifact, path, result.author, check.valid) in have:
                    continue
                await self._items.record_artifact(
                    session,
                    NewWorkItemArtifact(
                        work_item_id=work_item_id,
                        artifact_name=check.artifact,
                        path=path,
                        author=result.author,
                        contract_version=pinned.ref,
                        schema_valid=check.valid,
                    ),
                )


def _require_running(record: WorkItemRecord) -> None:
    if record.state is not WorkItemStateType.RUNNING:
        raise StepRefusedError(
            f"work item {record.work_item_id} is stopped: {record.stop_reason} "
            f"(by {record.stopped_by})"
        )


def _step_description(
    pinned: PinnedContract, work_item_id: UUID, node: str, visit: int, role: str
) -> str:
    produces = pinned.workflow.nodes[node].produces
    lines = [
        f"Work item: {work_item_id}",
        f"Step: {node} visit {visit} (role {role})",
        f"Contract: {pinned.ref} at {pinned.commit}",
    ]
    for artifact in produces:
        spec = pinned.contract.artifacts[artifact]
        try:
            where = artifact_path(pinned.contract, artifact, str(work_item_id))
        except StepRefusedError:
            where = spec.path
        lines.append(f"Produces {artifact}: {where}")
    return "\n".join(lines)


def _attached_path(check: ArtifactCheck, work_item_id: UUID, result: StepResultInput) -> str:
    """Where an artifact is: its file path, or the pull request that stands for it."""
    if check.kind is not ArtifactKindType.PULL_REQUEST:
        return check.path
    for ref in result.pull_requests:
        if ref.item_id == str(work_item_id) and ref.node == result.node:
            return f"{ref.repo}#{ref.number}"
    return check.path
