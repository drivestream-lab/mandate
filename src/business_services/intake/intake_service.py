"""Intake and the issue tree (INT-01, INT-02, ADR-006, D26): a brief becomes an initiative, its
branch and desk, its root issue and its lane issue; and every step of the lane is opened under
the lane issue, assigned to the persona the pin names. Mandate acts as the board, which may nest
to any depth; no agent creates or closes an initiative, lane or step issue.

Every write is idempotent (ER-01): the branch and desk are taken when they exist, the root issue
carries Paperclip's idempotency key, and a child issue is found by its title before it is made.
"""

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_service import LedgerService
from src.business_services.ledger.version_stamp import act_stamp
from src.business_services.pin.pin_service import PinService
from src.configs.desk_settings import DeskSettings
from src.engine.hiring.agent_rules import agent_name, find_agent
from src.engine.intake.intake_rules import (
    left_open,
    lane_description,
    lane_title,
    root_description,
    root_title,
    step_title,
)
from src.engine.ledger.idempotency_key import idempotency_key
from src.engine.pin.pin_routes import node
from src.engine.routing.step_rules import (
    authorise_body,
    deliverable_kind,
    entry_node,
    lane_owner,
    node_lane,
    step_body,
    stale_desk,
    step_persona,
    watcher,
)
from src.engine.routing.watch_rules import watchdog_instructions
from src.infra_services.desk_service import DeskService, initiative_branch
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.models.github_models import GitHubAppRoleType
from src.models.initiative_models import (
    InitiativeOpening,
    InitiativeTree,
    IssueRef,
    LaneFacts,
    LaneIssue,
    OpenStep,
)
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType
from src.models.pin_models import WorkflowNodeType
from src.models.paperclip_models import (
    IssueDraft,
    IssueStatusType,
    TreeControlModeType,
    TreeHoldStatusType,
)
from src.models.workflow_models import (
    CloseInitiativeRequest,
    InitiativeInput,
    LaneMoveRequest,
    OpenInitiativeRequest,
    OpenStepRequest,
)


class IntakeError(RuntimeError):
    """Intake or a step cannot be opened; the message is the cause. The workflow stops there."""


class IntakeService(BaseBusinessService):
    @inject
    def __init__(
        self,
        paperclip: PaperclipService,
        github: GitHubAppService,
        desks: DeskService,
        ledger: LedgerService,
        pins: PinService,
    ) -> None:
        super().__init__()
        self._paperclip = paperclip
        self._github = github
        self._desks = desks
        self._ledger = ledger
        self._pins = pins
        self._desk_settings = DeskSettings.get_instance()

    async def open_initiative(self, request: OpenInitiativeRequest) -> InitiativeOpening:
        initiative = request.initiative
        intake = initiative.intake
        if intake is None:
            raise IntakeError(f"{initiative.initiative} has no brief; intake needs one")
        pin = self._pins.pin
        manifest = self._pins.manifest
        entry = entry_node(pin)
        lane = node_lane(pin, entry)
        owner = lane_owner(pin, manifest.manifest, lane)
        repo = initiative.meta_repo
        branch = initiative_branch(initiative.initiative)
        await self._ensure_branch(initiative, repo, branch)
        token = await self._github.client(GitHubAppRoleType.READ).token()
        desk = await self._desks.prepare(
            initiative.programme,
            initiative.owner,
            repo,
            initiative.initiative,
            initiative.base_branch,
            token,
        )
        desk_seen = self._desk_settings.agent_path(desk.path)
        root = await self._paperclip.create_issue(
            IssueDraft(
                title=root_title(initiative.initiative, intake.title),
                description=root_description(
                    initiative.initiative, intake.title, intake.brief, intake.operator
                ),
                status=IssueStatusType.TODO,
                idempotency_key=f"mandate/{initiative.programme}/{initiative.initiative}/root",
            )
        )
        facts = LaneFacts(
            initiative=initiative.initiative,
            lane=lane,
            owner=owner,
            root_issue_id=root.id,
            desk=desk_seen,
            branch=branch,
        )
        lane_issue = await self._paperclip.child_titled(
            root.id,
            IssueDraft(
                title=lane_title(lane, initiative.initiative),
                description=lane_description(facts),
                status=IssueStatusType.TODO,
            ),
        )
        tree = InitiativeTree(
            root=IssueRef(issue_id=root.id, identifier=root.identifier),
            lane=LaneIssue(
                issue_id=lane_issue.id, identifier=lane_issue.identifier, lane=lane, owner=owner
            ),
            repo=repo,
            branch=branch,
            desk=desk_seen,
        )
        await self._record(
            initiative,
            None,
            lane,
            1,
            "initiative-opened",
            LedgerEntryType.INITIATIVE_OPENED,
            intake.operator,
            {
                "root_issue_id": root.id,
                "root_identifier": root.identifier,
                "lane_issue_id": lane_issue.id,
                "lane_identifier": lane_issue.identifier,
                "repo": repo,
                "branch": branch,
                "desk": desk_seen,
                "desk_head": desk.head,
                "entry": entry,
                "title": intake.title,
                "reason": intake.reason,
            },
        )
        return InitiativeOpening(tree=tree, entry=entry)

    async def open_step(self, request: OpenStepRequest) -> OpenStep:
        pin = self._pins.pin
        manifest = self._pins.manifest.manifest
        tree = request.tree
        initiative = request.initiative
        lane = tree.lane.lane
        persona = step_persona(pin, manifest, request.node, lane)
        agent = find_agent(
            await self._paperclip.agents(), agent_name(initiative.programme, persona)
        )
        if agent is None:
            raise IntakeError(f"no hired agent for {persona}; the programme is not ready")
        deliverable = deliverable_kind(pin, request.node)
        await self._sync_desk(initiative, tree)
        external_action = node(pin, request.node).type is WorkflowNodeType.EXTERNAL_ACTION
        if external_action:
            body = authorise_body(
                initiative.initiative,
                request.node,
                request.round,
                tree.branch,
                tree.root.identifier,
                request.note,
            )
        else:
            body = step_body(
                initiative.initiative,
                request.node,
                request.round,
                tree.desk,
                tree.branch,
                tree.root.identifier,
                deliverable,
                request.note,
            )
        issue = await self._paperclip.child_titled(
            tree.lane.issue_id,
            IssueDraft(
                title=step_title(request.node, initiative.initiative, request.round),
                description=body,
                status=IssueStatusType.TODO,
                assignee_agent_id=agent.id,
            ),
        )
        await self._watch(initiative, request.node, issue.id, issue.identifier)
        step = OpenStep(
            issue_id=issue.id,
            identifier=issue.identifier,
            node=request.node,
            round=request.round,
            persona=persona,
            agent_id=agent.id,
            deliverable=deliverable,
            external_action=external_action,
        )
        await self.write_lane_facts(
            initiative, tree, current_step=f"{step.node} ({step.identifier})"
        )
        await self._record(
            initiative,
            request.node,
            lane,
            request.round,
            "step-opened",
            LedgerEntryType.STEP_OPENED,
            "mandate",
            {
                "root_issue_id": tree.root.issue_id,
                "step_issue_id": issue.id,
                "step_identifier": issue.identifier,
                "persona": persona,
                "agent": agent.id,
                "round": request.round,
                "deliverable": deliverable.value,
            },
        )
        return step

    async def close_initiative(self, request: CloseInitiativeRequest) -> None:
        """Cancel the tree (Paperclip's cancel hold, which also stops runs in it) and record it.

        Watchdogs on open steps end first: a step's watchdog reviews the step as it is cancelled,
        and Paperclip opens that review as a new child of the step after the hold, outside the
        cancel (MAN-835). Anything still open under the root after the hold is cancelled too."""
        tree = request.tree
        for issue in left_open(await self._paperclip.descendants(tree.root.issue_id)):
            if await self._paperclip.watchdog(issue.id) is not None:
                await self._paperclip.remove_watchdog(issue.id)
        holds = await self._paperclip.tree_holds(tree.root.issue_id)
        if not any(
            hold.mode is TreeControlModeType.CANCEL and hold.status is TreeHoldStatusType.ACTIVE
            for hold in holds
        ):
            await self._paperclip.hold_tree(
                tree.root.issue_id, TreeControlModeType.CANCEL, request.reason
            )
        swept: list[str] = []
        for issue in left_open(await self._paperclip.descendants(tree.root.issue_id)):
            await self._paperclip.set_issue_status(issue.id, IssueStatusType.CANCELLED)
            swept.append(issue.id)
        await self._record(
            request.initiative,
            None,
            tree.lane.lane,
            1,
            "initiative-closed",
            LedgerEntryType.INITIATIVE_CLOSED,
            "mandate",
            {
                "root_issue_id": tree.root.issue_id,
                "reason": request.reason,
                "swept": ",".join(swept),
            },
        )

    async def _watch(
        self, initiative: InitiativeInput, node_id: str, issue_id: str, identifier: str
    ) -> None:
        """A task watchdog on the step, held by the coordinator (WCH-01, D26); the lane issue
        never has one. Set once: a step that has one keeps it."""
        if await self._paperclip.watchdog(issue_id) is not None:
            return
        persona = watcher(self._pins.manifest.manifest)
        agent = find_agent(
            await self._paperclip.agents(), agent_name(initiative.programme, persona)
        )
        if agent is None:
            raise IntakeError(f"no hired agent for {persona}; the programme is not ready")
        await self._paperclip.set_watchdog(
            issue_id,
            agent.id,
            watchdog_instructions(initiative.initiative, node_id, identifier),
        )

    async def hold_lane(self, request: LaneMoveRequest) -> None:
        """Hold the lane at a node (a blocking gate, a loop at its cap, the lane's end in this
        wave): the facts say where, the lane issue says why, the ledger records it."""
        tree = request.tree
        at = request.decision.node
        await self.write_lane_facts(request.initiative, tree, held_at=at)
        await self._paperclip.add_comment(tree.lane.issue_id, f"Held at {at}: {request.reason}")
        await self._record(
            request.initiative,
            at,
            tree.lane.lane,
            request.decision.round,
            "lane-held",
            LedgerEntryType.LANE_HELD,
            "mandate",
            {
                "root_issue_id": tree.root.issue_id,
                "held_at": at,
                "decision": request.decision.kind.value,
                "reason": request.reason,
            },
        )

    async def close_lane(self, request: LaneMoveRequest) -> None:
        """Close the lane where the pin stops it: the lane and the root issue go done."""
        tree = request.tree
        await self.write_lane_facts(request.initiative, tree, closed=True)
        for issue_id in (tree.lane.issue_id, tree.root.issue_id):
            issue = await self._paperclip.issue(issue_id)
            if issue.status not in (IssueStatusType.DONE, IssueStatusType.CANCELLED):
                await self._paperclip.add_comment(issue_id, f"Closed: {request.reason}")
                await self._paperclip.set_issue_status(issue_id, IssueStatusType.DONE)
        await self._record(
            request.initiative,
            None,
            tree.lane.lane,
            1,
            "lane-closed",
            LedgerEntryType.LANE_CLOSED,
            "mandate",
            {"root_issue_id": tree.root.issue_id, "reason": request.reason},
        )

    async def _sync_desk(self, initiative: InitiativeInput, tree: InitiativeTree) -> None:
        """Before a step wakes, its desk is at the branch's head with nothing left over (RTE-05):
        a desk behind the branch follows it; a desk with changes stops the step."""
        token = await self._github.client(GitHubAppRoleType.READ).token()
        desk = await self._desks.prepare(
            initiative.programme,
            initiative.owner,
            tree.repo,
            initiative.initiative,
            initiative.base_branch,
            token,
        )
        remote = await self._github.client(GitHubAppRoleType.READ).branch_ref(
            tree.repo, tree.branch
        )
        if remote is None:
            raise IntakeError(f"{tree.repo} has no {tree.branch}")
        if remote.object.sha != desk.head:
            desk = await self._desks.follow(desk, token)
        refusal = stale_desk(await self._desks.changes(desk))
        if refusal is not None:
            raise IntakeError(refusal)

    async def write_lane_facts(
        self,
        initiative: InitiativeInput,
        tree: InitiativeTree,
        current_step: str | None = None,
        pull_request: str | None = None,
        held_at: str | None = None,
        closed: bool = False,
    ) -> None:
        facts = LaneFacts(
            initiative=initiative.initiative,
            lane=tree.lane.lane,
            owner=tree.lane.owner,
            root_issue_id=tree.root.issue_id,
            desk=tree.desk,
            branch=tree.branch,
            current_step=current_step,
            pull_request=pull_request,
            held_at=held_at,
            closed=closed,
        )
        await self._paperclip.update_issue_description(tree.lane.issue_id, lane_description(facts))

    async def _ensure_branch(self, initiative: InitiativeInput, repo: str, branch: str) -> None:
        forge = self._github.client(GitHubAppRoleType.FORGE)
        if await forge.branch_ref(repo, branch) is not None:
            return
        base = await forge.branch_ref(repo, initiative.base_branch)
        if base is None:
            raise IntakeError(f"{repo} has no {initiative.base_branch} to branch from")
        await forge.create_branch(repo, branch, base.object.sha)

    async def _record(
        self,
        initiative: InitiativeInput,
        step: str | None,
        lane: str,
        attempt: int,
        act: str,
        entry_type: LedgerEntryType,
        actor: str,
        payload: dict[str, str | int | None],
    ) -> None:
        loaded = self._pins.manifest
        await self._ledger.record(
            LedgerEntryDraft(
                idempotency_key=idempotency_key(
                    initiative.programme, initiative.initiative, step, attempt, act
                ),
                entry_type=entry_type,
                programme=initiative.programme,
                initiative=initiative.initiative,
                lane=lane,
                step=step,
                actor=actor,
                version_stamp=act_stamp(self._pins.pin, loaded.manifest_hash),
                payload=dict(payload),
            )
        )
