"""Engineering readiness: the stage between a validated product PRD and PRD acceptance.

The principal engineer grounds the PRD (every claim about what exists cites code at a commit, the
service catalogue or the platform contract; an uncited claim is refused) and asks the PM product
questions in Paperclip. Questions are records in the contract's question format. Only the PM
answers; any other answer is refused and recorded. The principal engineer proposes whether a
question blocks and the PM confirms; until then it blocks. Differences from product intent are
listed and the PM confirms each. The stage finishes only when nothing blocks, every difference is
confirmed and the five outputs are bound to the PRD version. A round past the contract's limit is
recorded for escalation. Every step is an event in the ledger; the state is what the events fold
to. Mandate compares typed facts here and judges nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_from_meta_service import (
    RepositoryAccess,
    RepositoryAccessError,
)
from src.business_services.roles.role_service import RoleService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.gates.digest_rules import file_digest
from src.engine.readiness.question_rules import (
    answer_refusal,
    citation_refusal,
    current_round,
    finish_blockers,
    lines_refusal,
    fold_events,
    measures,
    question_format_refusal,
    round_past_limit,
    uncited_claims,
)
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.contract_models import PinnedContract
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import DecisionOption, DecisionRecord, LedgerEntryType, RungType
from src.models.paperclip_models import (
    InteractionStatusType,
    NewQuestion,
    PaperclipQuestion,
    QuestionOption,
    ResolverPolicyType,
)
from src.models.readiness_models import (
    Citation,
    Difference,
    GroundedClaim,
    ProductQuestion,
    ReadinessEvent,
    ReadinessEventType,
    ReadinessMeasures,
    ReadinessOutput,
    ReadinessState,
)
from src.models.role_models import AgentAction
from src.models.signoff_models import MANDATE_ACTOR

PRD_ARTIFACT = "prd"
RAISER_ROLE = "principal-engineer"
PM_ROLE = "product-manager"
CONFIRM_OPTION = "confirm"
REJECT_OPTION = "reject"
_WORKFLOW_VERSION = "readiness/1"
_TYPED_RULE = "typed-rule"
_RECORDED = "recorded-from-source"


class ReadinessRefusedError(BaseAppException):
    """Something the stage does not allow; the refusal is in the ledger."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(code=code, message=detail, status_code=409)


@dataclass(frozen=True)
class ReadinessWiring:
    """The people who hold the PM role (Paperclip user ids), who may be hired (the people whose
    hiring decisions count) and the stamp on what the stage records."""

    product_managers: frozenset[str]
    hiring_holders: frozenset[str]
    stamp: VersionStamp


def _role(work_item_id: UUID) -> str:
    return f"readiness {work_item_id}"


class ReadinessService(BaseBusinessService):
    """Runs the readiness stage of one work item against one PRD version."""

    @inject
    def __init__(
        self,
        postgres: PostgresService,
        ledger: LedgerAppendService,
        repository: LedgerRepository,
        roles: RoleService,
        items: WorkItemRepository,
        paperclip: PaperclipService,
        repositories: RepositoryAccess,
        wiring: ReadinessWiring,
    ) -> None:
        super().__init__()
        self._postgres = postgres
        self._ledger = ledger
        self._repository = repository
        self._roles = roles
        self._items = items
        self._paperclip = paperclip
        self._repositories = repositories
        self._wiring = wiring

    async def begin(
        self, work_item_id: UUID, prd_version: str, pinned: PinnedContract, repo: str
    ) -> ReadinessState:
        """Start the stage for one PRD version (the head the prd gate decides on). The item's PRD
        must have passed validation and must be readable in `repo` at that exact head, on a
        contract that carries the question format and a round limit. Anything else is refused."""
        refusal = self._contract_refusal(pinned)
        if refusal is None:
            refusal = await self._prd_refusal(work_item_id, prd_version, repo)
        if refusal is not None:
            raise await self._refuse(work_item_id, prd_version, "READINESS_NOT_STARTABLE", refusal)
        state = await self.state(work_item_id, prd_version)
        if not state.started:
            await self._record(
                work_item_id,
                ReadinessEvent(
                    type=ReadinessEventType.STARTED, prd_version=prd_version, detail=repo
                ),
            )
        return await self.state(work_item_id, prd_version)

    async def _prd_refusal(self, work_item_id: UUID, prd_version: str, repo: str) -> str | None:
        async with self._postgres.get_session() as session:
            valid = [
                a
                for a in await self._items.artifacts(session, work_item_id)
                if a.artifact_name == PRD_ARTIFACT and a.schema_valid
            ]
        if not valid:
            return "the PRD has not passed validation, so readiness cannot start"
        try:
            await self._repositories.read_file(repo, valid[-1].path, prd_version)
        except RepositoryAccessError as error:
            return f"the validated PRD is not at {prd_version}: {error}"
        return None

    async def ground(
        self,
        work_item_id: UUID,
        prd_version: str,
        claims: Sequence[GroundedClaim],
        programme_repos: frozenset[str],
    ) -> None:
        """Accept the grounding report only when every claim cites something and every citation
        resolves: a repo of the programme, a commit that exists, a path at that commit and lines
        within the file. Anything else is refused and recorded."""
        uncited = uncited_claims(claims)
        problems = [f"uncited claim: {statement}" for statement in uncited]
        if not claims:
            problems.append("the report has no claims")
        for claim in claims:
            for citation in claim.citations:
                problem = await self._citation_problem(citation, programme_repos)
                if problem is not None:
                    problems.append(f"{claim.statement}: {problem}")
        if problems:
            code = "CLAIM_NOT_CITED" if uncited or not claims else "CITATION_NOT_RESOLVED"
            raise await self._refuse(work_item_id, prd_version, code, "; ".join(problems))
        await self._record(
            work_item_id, ReadinessEvent(type=ReadinessEventType.GROUNDED, prd_version=prd_version)
        )

    async def _citation_problem(self, citation: Citation, repos: frozenset[str]) -> str | None:
        refusal = citation_refusal(citation, repos)
        if refusal is not None:
            return refusal
        try:
            resolved = await self._repositories.resolve_commit(citation.repo, citation.commit)
            text = await self._repositories.read_file(citation.repo, citation.path, citation.commit)
        except RepositoryAccessError as error:
            return f"does not resolve: {error}"
        if resolved != citation.commit:
            return f"{citation.commit} is not a commit of {citation.repo}"
        return lines_refusal(citation, text)

    async def raise_question(
        self,
        work_item_id: UUID,
        prd_version: str,
        pinned: PinnedContract,
        programme: str,
        issue_id: str,
        question: ProductQuestion,
        options: tuple[QuestionOption, ...],
    ) -> PaperclipQuestion:
        """Record the question in its round and ask it in Paperclip. Only the hired principal
        engineer raises one; a round past the limit is recorded for escalation."""
        await self._require_unfinished(work_item_id, prd_version)
        await self._require_engineer(work_item_id, prd_version, programme, question.raiser, "ask")
        limit = self._max_rounds(pinned)
        state = await self.state(work_item_id, prd_version)
        number = current_round(state.questions)
        recorded = question.model_copy(update={"round": number, "answer": None, "blocks": True})
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.QUESTION_RAISED,
                prd_version=prd_version,
                question=recorded,
                options=options,
            ),
        )
        if round_past_limit(number, limit) and number not in state.escalated_rounds:
            await self._record(
                work_item_id,
                ReadinessEvent(
                    type=ReadinessEventType.ESCALATED,
                    prd_version=prd_version,
                    detail=str(number),
                ),
            )
        return await self._ask(
            work_item_id,
            issue_id,
            recorded.question_id,
            recorded.question,
            f"{recorded.scenario}\n\nExample: {recorded.example}\n\n"
            f"Recommendation: {recorded.recommendation}",
            options,
        )

    async def propose_blocking(
        self,
        work_item_id: UUID,
        prd_version: str,
        programme: str,
        proposer: str,
        question_id: str,
        blocks: bool,
    ) -> None:
        """The principal engineer's proposal; it changes nothing until the PM confirms."""
        await self._require_unfinished(work_item_id, prd_version)
        await self._require_engineer(work_item_id, prd_version, programme, proposer, "propose")
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.BLOCKING_PROPOSED,
                prd_version=prd_version,
                subject=question_id,
                flag=blocks,
                detail=proposer,
            ),
            actor=proposer,
        )

    async def confirm_blocking(
        self,
        work_item_id: UUID,
        prd_version: str,
        programme: str,
        confirmer: str,
        question_id: str,
        blocks: bool,
    ) -> None:
        """Only the PM (a configured person or the agent hired as product manager) confirms
        whether a question blocks, and never the one who raised it."""
        await self._require_unfinished(work_item_id, prd_version)
        state = await self.state(work_item_id, prd_version)
        found = next((q for q in state.questions if q.question.question_id == question_id), None)
        who = () if found is None else (found.question.raiser, found.proposed_by)
        refusal = await self._pm_refusal(confirmer, who, programme)
        if refusal is not None:
            raise await self._refuse(
                work_item_id,
                prd_version,
                "ONLY_THE_PM_ANSWERS",
                f"{question_id}: {refusal}",
                once=True,
            )
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.BLOCKING_CONFIRMED,
                prd_version=prd_version,
                subject=question_id,
                flag=blocks,
            ),
            actor=confirmer,
        )

    async def record_answer(
        self,
        work_item_id: UUID,
        prd_version: str,
        programme: str,
        question_id: str,
        asked: PaperclipQuestion,
    ) -> bool:
        """Record the answer Paperclip holds, if a PM gave it. Another person's answer is refused
        and recorded, and the question stays open. False while the question is unanswered."""
        current = await self._current(asked)
        if current.status is not InteractionStatusType.ANSWERED:
            return False
        state = await self.state(work_item_id, prd_version)
        found = next((q for q in state.questions if q.question.question_id == question_id), None)
        chosen = _chosen(current, question_id)
        if found is None or chosen is None:
            raise await self._refuse(
                work_item_id, prd_version, "ANSWER_NOT_FOR_QUESTION", f"no answer to {question_id}"
            )
        resolver = current.resolved_by_user_id or current.resolved_by_agent_id
        refusal = await self._pm_refusal(
            resolver, (found.question.raiser, found.proposed_by), programme
        )
        if refusal is not None:
            raise await self._refuse(
                work_item_id,
                prd_version,
                "ONLY_THE_PM_ANSWERS",
                f"{question_id}: {refusal}",
                once=True,
            )
        label = next((o.label for o in found.options if o.id == chosen), None)
        if label is None:
            raise await self._refuse(
                work_item_id, prd_version, "ANSWER_NOT_OFFERED", f"{chosen} was not offered"
            )
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.ANSWERED,
                prd_version=prd_version,
                subject=question_id,
                detail=label,
            ),
            actor=str(resolver),
        )
        return True

    async def list_difference(
        self,
        work_item_id: UUID,
        prd_version: str,
        programme: str,
        raiser: str,
        issue_id: str,
        difference: Difference,
    ) -> PaperclipQuestion:
        """Record a difference from product intent and ask the PM to confirm it."""
        await self._require_unfinished(work_item_id, prd_version)
        await self._require_engineer(work_item_id, prd_version, programme, raiser, "list")
        difference = difference.model_copy(update={"raiser": raiser})
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.DIFFERENCE_LISTED,
                prd_version=prd_version,
                difference=difference,
            ),
            actor=raiser,
        )
        return await self._ask(
            work_item_id,
            issue_id,
            difference.difference_id,
            f"Confirm difference {difference.difference_id}",
            f"Product intent: {difference.intent}\n\nEngineering-ready PRD: "
            f"{difference.engineering_ready}",
            (
                QuestionOption(id=CONFIRM_OPTION, label="Confirm the difference"),
                QuestionOption(id=REJECT_OPTION, label="Reject it"),
            ),
        )

    async def record_difference_answer(
        self,
        work_item_id: UUID,
        prd_version: str,
        programme: str,
        difference_id: str,
        asked: PaperclipQuestion,
    ) -> bool:
        """Record the PM's confirmation or rejection; anyone else's answer is refused."""
        current = await self._current(asked)
        if current.status is not InteractionStatusType.ANSWERED:
            return False
        chosen = _chosen(current, difference_id)
        state = await self.state(work_item_id, prd_version)
        raiser = next(
            (
                d.difference.raiser
                for d in state.differences
                if d.difference.difference_id == difference_id
            ),
            None,
        )
        resolver = current.resolved_by_user_id or current.resolved_by_agent_id
        refusal = await self._pm_refusal(resolver, (raiser,), programme)
        if refusal is not None or chosen not in (CONFIRM_OPTION, REJECT_OPTION):
            raise await self._refuse(
                work_item_id,
                prd_version,
                "ONLY_THE_PM_ANSWERS",
                f"{difference_id}: {refusal or f'{chosen} is not an answer to the difference'}",
                once=True,
            )
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.DIFFERENCE_CONFIRMED,
                prd_version=prd_version,
                subject=difference_id,
                flag=chosen == CONFIRM_OPTION,
            ),
            actor=str(resolver),
        )
        return True

    async def bind_outputs(
        self, work_item_id: UUID, prd_version: str, repo: str, outputs: Sequence[ReadinessOutput]
    ) -> None:
        """Bind the outputs to the PRD version they came from. Each is read in `repo` at that
        version and its digest recomputed with the contract's rule; a missing file, a digest that
        differs or an output of another version is refused."""
        await self._require_unfinished(work_item_id, prd_version)
        problems = [
            f"{o.type.value} came from another PRD version"
            for o in outputs
            if o.prd_version != prd_version
        ]
        for output in outputs:
            if output.prd_version != prd_version:
                continue
            try:
                text = await self._repositories.read_file(repo, output.path, prd_version)
            except RepositoryAccessError as error:
                problems.append(f"{output.type.value} is not at {output.path}: {error}")
                continue
            if file_digest(text.encode("utf-8")) != output.digest:
                problems.append(f"{output.type.value} at {output.path} does not match its digest")
        if problems:
            code = (
                "OUTPUT_FROM_OTHER_PRD_VERSION"
                if any("another PRD version" in p for p in problems)
                else "OUTPUT_NOT_AT_PRD_VERSION"
            )
            raise await self._refuse(work_item_id, prd_version, code, "; ".join(problems))
        await self._record(
            work_item_id,
            ReadinessEvent(
                type=ReadinessEventType.OUTPUTS_BOUND,
                prd_version=prd_version,
                outputs=tuple(outputs),
            ),
        )

    async def finish(self, work_item_id: UUID, prd_version: str) -> ReadinessMeasures:
        """Finish the stage when nothing holds it, and record its measures."""
        state = await self.state(work_item_id, prd_version)
        blockers = finish_blockers(state, prd_version)
        if blockers:
            raise await self._refuse(
                work_item_id, prd_version, "READINESS_NOT_FINISHED", "; ".join(blockers)
            )
        result = measures(state)
        if not state.finished:
            await self._record(
                work_item_id,
                ReadinessEvent(
                    type=ReadinessEventType.FINISHED,
                    prd_version=prd_version,
                    detail=result.model_dump_json(),
                ),
            )
        return result

    async def unfinished_reason(self, work_item_id: UUID, prd_version: str) -> str | None:
        """Why PRD acceptance must wait, or None only when the stage finished for this PRD version
        and nothing holds it now. The blockers are checked again every time, never taken from the
        finished event alone. Reads only: the gate check asks this on every evaluation."""
        state = await self.state(work_item_id, prd_version)
        if not state.finished:
            return f"readiness has not finished for PRD version {prd_version}"
        blockers = finish_blockers(state, prd_version)
        if blockers:
            return f"readiness no longer holds for PRD version {prd_version}: " + "; ".join(
                blockers
            )
        return None

    async def require_finished(self, work_item_id: UUID, prd_version: str) -> None:
        """Refuse, and record the refusal, unless readiness finished for this PRD version."""
        reason = await self.unfinished_reason(work_item_id, prd_version)
        if reason is not None:
            raise await self._refuse(work_item_id, prd_version, "READINESS_NOT_FINISHED", reason)

    async def state(self, work_item_id: UUID, prd_version: str) -> ReadinessState:
        async with self._postgres.get_session() as session:
            entries = await self._repository.read_all(session)
        events = [
            event
            for entry in entries
            if entry.entry_type == LedgerEntryType.DECISION
            and (record := DecisionRecord.model_validate(entry.payload)).role == _role(work_item_id)
            and record.target_version == prd_version
            and (event := ReadinessEvent.model_validate_json(record.reasons[0])).type
            is not ReadinessEventType.REFUSED
        ]
        return fold_events(events)

    # Helpers.

    def _contract_refusal(self, pinned: PinnedContract) -> str | None:
        fields = pinned.contract.records.question
        if fields is None:
            return "the contract has no question record"
        if pinned.contract.defaults.max_rounds is None:
            return "the contract sets no round limit"
        return question_format_refusal(fields.fields)

    def _max_rounds(self, pinned: PinnedContract) -> int:
        limit = pinned.contract.defaults.max_rounds
        if limit is None:
            raise ReadinessRefusedError("NO_ROUND_LIMIT", "the contract sets no round limit")
        return limit

    async def _require_engineer(
        self, work_item_id: UUID, prd_version: str, programme: str, agent: str, activity: str
    ) -> None:
        action = AgentAction(
            agent_id=agent, programme=programme, role=RAISER_ROLE, activity=activity
        )
        await self._roles.require_in_role(action, self._wiring.hiring_holders, self._wiring.stamp)

    async def _pm_refusal(
        self, resolver: str | None, involved: tuple[str | None, ...], programme: str
    ) -> str | None:
        """Why this is not the PM's word: a configured person, or an agent the ledger shows hired
        into the product manager role on this programme, and never one who raised the question or
        proposed on it, nor any agent hired as principal engineer on the programme."""
        assignments = await self._roles.assignments(self._wiring.hiring_holders)
        on_programme = [item for item in assignments if item.programme == programme]
        hired = frozenset(i.agent_id for i in on_programme if i.role == PM_ROLE)
        engineers = frozenset(i.agent_id for i in on_programme if i.role == RAISER_ROLE)
        excluded = engineers | frozenset(x for x in involved if x is not None)
        return answer_refusal(resolver, excluded, self._wiring.product_managers, hired)

    async def _require_unfinished(self, work_item_id: UUID, prd_version: str) -> None:
        """Once the stage finished for a PRD version it is closed: a later change needs a new PRD
        version, which starts its own readiness."""
        if (await self.state(work_item_id, prd_version)).finished:
            raise await self._refuse(
                work_item_id,
                prd_version,
                "READINESS_ALREADY_FINISHED",
                f"readiness finished for PRD version {prd_version}; a change needs a new version",
            )

    async def _current(self, asked: PaperclipQuestion) -> PaperclipQuestion:
        for question in await self._paperclip.list_questions(asked.issue_id):
            if question.id == asked.id:
                return question
        raise ReadinessRefusedError("QUESTION_MISSING", f"question {asked.id} is not on its issue")

    async def _ask(
        self,
        work_item_id: UUID,
        issue_id: str,
        question_id: str,
        title: str,
        prompt: str,
        options: tuple[QuestionOption, ...],
    ) -> PaperclipQuestion:
        step = f"readiness:{question_id}"
        run = await self._paperclip.open_run(str(work_item_id), step)
        return await self._paperclip.open_question(
            run,
            str(work_item_id),
            step,
            issue_id,
            NewQuestion(
                question_id=question_id,
                title=title,
                prompt=prompt,
                options=options,
                resolver_policy=ResolverPolicyType.BOARD_OR_AGENTS,
            ),
        )

    async def _refuse(
        self, work_item_id: UUID, prd_version: str, code: str, detail: str, once: bool = False
    ) -> ReadinessRefusedError:
        event = ReadinessEvent(
            type=ReadinessEventType.REFUSED, prd_version=prd_version, detail=f"{code}: {detail}"
        )
        if not (once and await self._already_refused(work_item_id, event)):
            await self._record(work_item_id, event)
        return ReadinessRefusedError(code, detail)

    async def _already_refused(self, work_item_id: UUID, event: ReadinessEvent) -> bool:
        """True when this very refusal is already in the ledger, so a poll records it once."""
        records = await self._ledger.decision_records(
            MANDATE_ACTOR, _role(work_item_id), event.prd_version
        )
        return any(
            ReadinessEvent.model_validate_json(r.reasons[0]) == event
            for r in records
            if r.choice == ReadinessEventType.REFUSED.value
        )

    async def _record(
        self, work_item_id: UUID, event: ReadinessEvent, actor: str = MANDATE_ACTOR
    ) -> None:
        await self._ledger.append_decision(
            DecisionRecord(
                actor=actor,
                role=_role(work_item_id),
                rung=RungType.L0,
                options_offered=(
                    DecisionOption(option_id=event.type.value, description=event.type.value),
                ),
                choice=event.type.value,
                reasons=(event.model_dump_json(),),
                evidence=(),
                target_version=event.prd_version,
                workflow_version=_WORKFLOW_VERSION,
                model_version=_TYPED_RULE if actor == MANDATE_ACTOR else _RECORDED,
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
        )


def _chosen(question: PaperclipQuestion, question_id: str) -> str | None:
    if question.result is None:
        return None
    for answer in question.result.answers:
        if answer.question_id == question_id and len(answer.option_ids) == 1:
            return answer.option_ids[0]
    return None
