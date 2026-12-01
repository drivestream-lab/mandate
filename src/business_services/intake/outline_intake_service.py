"""Outline intake: an initiative starts only from an outline the programme lead submitted, that
meets the outline standard of the pinned skills release, and that the intent decision owner
accepted.

A failing outline comes back naming each missing section and nothing starts. A passing one is put
to the decision owner as a Paperclip question with the deciding role's call sealed first; the
decision is recorded under the holder, and acceptance creates the initiative with an id that
follows the contract's convention and starts its work item at the workflow's entrypoint. The same
outline (by content digest, on the same programme) never makes a second question or initiative.
No feature initiative starts before the programme's walking skeleton is released, and a changed
repo, role, owner or workflow version must be a recorded decision first. Every refusal is recorded
in the ledger. Mandate compares typed facts here; it judges nothing.
"""

import hashlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid5

from injector import inject
from sqlalchemy import text

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.non_merge_decision_service import NonMergeDecisionService
from src.business_services.gates.sealed_call_service import DecidingRoleCallSource
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.business_services.programmes.programme_from_meta_service import (
    RepositoryAccess,
    RepositoryAccessError,
)
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.business_services.runner.gate_resume_service import (
    DECLINED_OUTCOME,
    PASS_OUTCOME,
    GateResumeService,
)
from src.business_services.runner.step_runner_service import StepRunnerService
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.gates.non_merge_rules import decision_from_answer
from src.engine.intake.outline_rules import (
    ACCEPT_OPTION,
    STANDARD_DOCUMENT,
    STANDARD_PATH,
    OutlineRulesError,
    initiative_entrypoint,
    initiative_id,
    outline_brief,
    outline_gate,
    outline_digest,
    outline_gaps,
    parse_outline_standard,
    walking_skeleton_refusal,
)
from src.engine.intake.programme_change_rules import programme_changes
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.contract_models import Naming, PinnedContract, WorkflowDefinition
from src.models.intake_models import (
    OutlineIntakeResult,
    OutlineOutcomeType,
    OutlineSubmission,
)
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import (
    DecisionOption,
    DecisionRecord,
    EvidenceReference,
    LedgerEntryType,
    RungType,
)
from src.models.paperclip_models import InteractionStatusType, NewIssue, PaperclipQuestion
from src.models.programme_models import Programme, ProgrammeConfig
from src.models.signoff_models import MANDATE_ACTOR
from src.models.step_models import GateResumeResult, GateResumeStateType

_WORKFLOW_VERSION = "outline-intake/1"
_INTAKE_ROLE = "outline-intake"
_CONFIG_ROLE = "programme-config"
_RELEASE_ROLE = "walking-skeleton-release"
_IDENTITY_VERSION = "recorded-from-source"
_TYPED_RULE = "typed-rule"
_NAMESPACE = UUID("3b0d6f3e-6f0a-4a43-9d57-5a1c0f4a7e11")
_REFUSED, _ASKED, _CREATED, _RETURNED, _DECLINED = (
    "refused",
    "asked",
    "created",
    "returned",
    "declined",
)
_RESUME_FAILED = "resume-failed"
_SUBMITTER_EVIDENCE = "submitter"
_BASELINE, _APPROVE_CHANGE = "baseline", "approve"
_ISSUE_EVIDENCE, _GATE_EVIDENCE, _INITIATIVE_EVIDENCE = "issue", "gate", "initiative"
_WORK_ITEM_EVIDENCE, _CONFIG_EVIDENCE, _RELEASE_EVIDENCE = (
    "work-item",
    "programme-config",
    "release",
)


@dataclass(frozen=True)
class IntakeWiring:
    """Who may submit outlines (the programme's leads), whose answers count as the intent
    decision (the decision owners' Paperclip user ids) and the stamp on what intake records."""

    leads: frozenset[str]
    holders: frozenset[str]
    stamp: VersionStamp


class OutlineRefusedError(BaseAppException):
    """The submission is refused and the refusal is in the ledger."""

    def __init__(self, code: str, detail: str, status_code: int) -> None:
        super().__init__(code=code, message=detail, status_code=status_code)


def _section(slug: str, role: str) -> str:
    return f"{role} {slug}"


def work_item_for(slug: str, initiative: str) -> UUID:
    """The work item of an initiative: one id per programme and initiative, so a start repeats."""
    return uuid5(_NAMESPACE, f"{slug}:{initiative}")


def outline_question_id(digest: str) -> str:
    return f"outline-{digest[:24]}"


class OutlineIntakeService(BaseBusinessService):
    """Accepts outlines from the programme lead and starts initiatives from the ones accepted."""

    @inject
    def __init__(
        self,
        postgres: PostgresService,
        ledger: LedgerAppendService,
        repository: LedgerRepository,
        non_merge: NonMergeDecisionService,
        readiness: ProgrammeReadinessService,
        repositories: RepositoryAccess,
        runner: StepRunnerService,
        paperclip: PaperclipService,
        items: WorkItemRepository,
        wiring: IntakeWiring,
        resume: GateResumeService | None = None,
    ) -> None:
        super().__init__()
        self._postgres = postgres
        self._ledger = ledger
        self._repository = repository
        self._non_merge = non_merge
        self._readiness = readiness
        self._repositories = repositories
        self._runner = runner
        self._paperclip = paperclip
        self._items = items
        self._wiring = wiring
        self._resume = resume

    async def submit(
        self, programme: Programme, submission: OutlineSubmission, source: DecidingRoleCallSource
    ) -> OutlineIntakeResult:
        """Check an outline and, when it passes, put it to the decision owner. A repeat of an
        outline already asked, accepted or declined returns where it stands and opens nothing new.
        Submissions of one outline on one programme run one at a time."""
        slug = programme.config.programme_slug
        digest = outline_digest(submission.text)
        async with self._exclusive(f"{slug}:{digest}"):
            return await self._submit(programme, submission, source, slug, digest)

    async def _submit(
        self,
        programme: Programme,
        submission: OutlineSubmission,
        source: DecidingRoleCallSource,
        slug: str,
        digest: str,
    ) -> OutlineIntakeResult:
        if submission.submitter not in self._wiring.leads:
            raise await self._refuse(
                slug,
                digest,
                f"{submission.submitter} is not the programme lead",
                "NOT_THE_LEAD",
                403,
            )
        await self._require_unchanged(programme, digest)
        standard, pinned = await self._standard(programme, digest)
        gaps = outline_gaps(submission.text, standard)
        if gaps:
            await self._record_once(
                slug,
                digest,
                f"outline lacks: {', '.join(gaps)} (standard at {pinned.commit})",
                _RETURNED,
            )
            return OutlineIntakeResult(outcome=OutlineOutcomeType.RETURNED, gaps=gaps)
        initiative = await self._initiative_id(slug, digest, pinned.contract.naming)
        existing = await self._status(slug, digest)
        if existing is not None:
            return existing
        await self._require_may_start(programme, pinned.workflow, digest)
        brief = outline_brief(
            initiative,
            digest,
            submission.text,
            standard,
            programme.meta_commit,
            submission.submitter,
        )
        item = work_item_for(slug, initiative)
        run = await self._paperclip.open_run(str(item), "outline-issue")
        issue = await self._paperclip.create_issue(
            run, str(item), "outline-issue", NewIssue(title=brief.title)
        )
        opened, question = await self._non_merge.ask_in_paperclip(
            item,
            brief,
            issue.id,
            outline_question_id(digest),
            source,
            self._paperclip,
            self._wiring.stamp,
        )
        await self._record(
            slug,
            digest,
            _ASKED,
            f"outline from {submission.submitter} put to the decision owner as {initiative}",
            MANDATE_ACTOR,
            evidence=(
                _evidence(_INITIATIVE_EVIDENCE, initiative),
                _evidence(_ISSUE_EVIDENCE, f"{issue.id}:{question.id}"),
                _evidence(_GATE_EVIDENCE, str(opened.gate_id)),
                _evidence(_SUBMITTER_EVIDENCE, submission.submitter),
            ),
        )
        return OutlineIntakeResult(
            outcome=OutlineOutcomeType.ASKED,
            initiative_id=initiative,
            submitter=submission.submitter,
            gate_id=opened.gate_id,
            issue_id=issue.id,
            question_id=question.id,
        )

    async def settle(
        self, programme: Programme, submission: OutlineSubmission
    ) -> OutlineIntakeResult:
        """Read the decision owner's answer, record it once and, when it is an acceptance, create
        the initiative and start its work item. Repeating it changes nothing. Settlements of one
        outline on one programme run one at a time."""
        slug = programme.config.programme_slug
        digest = outline_digest(submission.text)
        async with self._exclusive(f"{slug}:{digest}"):
            settled = await self._settle(programme, submission, slug, digest)
        resume = await self._carry_on(programme, settled)
        return settled if resume is None else settled.model_copy(update={"resume": resume})

    async def _carry_on(
        self, programme: Programme, settled: OutlineIntakeResult
    ) -> GateResumeResult | None:
        """Once the intent decision is recorded, the work item moves along the outline gate's
        outcome for it: an acceptance is a pass and starts the next step for its role; a decline
        is no outcome of the gate unless the workflow defines one, so it moves nothing and that is
        recorded. A failure to resume never hides the decision: it is recorded with its cause and
        returned as a failed resume, and the next settle sends the decision again."""
        decided = settled.outcome in (OutlineOutcomeType.ACCEPTED, OutlineOutcomeType.DECLINED)
        if not decided or self._resume is None:
            return None
        if settled.initiative_id is None or settled.gate_id is None:
            return None
        slug = programme.config.programme_slug
        digest_target = str(settled.gate_id)
        try:
            pinned = await self._readiness.pinned_contract(programme)
            accepted = settled.outcome is OutlineOutcomeType.ACCEPTED
            return await self._resume.resume(
                programme,
                work_item_for(slug, settled.initiative_id),
                outline_gate(pinned.workflow),
                PASS_OUTCOME if accepted else DECLINED_OUTCOME,
                digest_target,
            )
        except Exception as error:  # the decision stands whatever the resume meets
            reason = f"the work item could not be carried on: {error}"
            await self._record_once(slug, digest_target, reason, _RESUME_FAILED)
            return GateResumeResult(state=GateResumeStateType.FAILED, reason=reason)

    async def _settle(
        self, programme: Programme, submission: OutlineSubmission, slug: str, digest: str
    ) -> OutlineIntakeResult:
        status = await self._status(slug, digest)
        if status is None:
            raise await self._refuse(
                slug, digest, "this outline was never put to a decision", "OUTLINE_NOT_ASKED", 409
            )
        if status.outcome in (OutlineOutcomeType.ACCEPTED, OutlineOutcomeType.DECLINED):
            return status
        if not (
            status.issue_id
            and status.question_id
            and status.gate_id
            and status.initiative_id
            and status.submitter
        ):
            raise await self._refuse(
                slug, digest, "the outline's record is incomplete", "OUTLINE_STATE_UNREADABLE", 500
            )
        question = await self._question(slug, digest, status.issue_id, status.question_id)
        read = decision_from_answer(question, outline_question_id(digest), self._wiring.holders)
        if read is None:
            if question.status is InteractionStatusType.ANSWERED:
                await self._record_once(
                    slug,
                    digest,
                    "the answer is not from a decision owner or not to this outline's question",
                )
            return status
        if read.holder == status.submitter:
            await self._record_once(
                slug, digest, f"{read.holder} submitted this outline and cannot accept it"
            )
            return status
        standard, pinned = await self._standard(programme, digest)
        gaps = outline_gaps(submission.text, standard)
        if gaps:
            await self._record_once(
                slug,
                digest,
                f"outline no longer meets the pinned standard, it lacks: {', '.join(gaps)} "
                f"(standard at {pinned.commit})",
                _RETURNED,
            )
            return OutlineIntakeResult(outcome=OutlineOutcomeType.RETURNED, gaps=gaps)
        brief = outline_brief(
            status.initiative_id,
            digest,
            submission.text,
            standard,
            programme.meta_commit,
            status.submitter,
        )
        await self._non_merge.record_decision(
            brief,
            read,
            RungType(programme.config.starting_rung.value),
            datetime.now(UTC),
            self._wiring.stamp,
            status.gate_id,
        )
        if read.option_id != ACCEPT_OPTION:
            await self._record(slug, digest, _DECLINED, f"declined by {read.holder}", MANDATE_ACTOR)
            return status.model_copy(update={"outcome": OutlineOutcomeType.DECLINED})
        item = work_item_for(slug, status.initiative_id)
        async with self._exclusive(slug):
            await self._require_unchanged(programme, digest)
            await self._require_may_start(programme, pinned.workflow, digest, status.initiative_id)
            await self._runner.start_work_item(
                programme, item, initiative_entrypoint(pinned.workflow)
            )
            await self._record(
                slug,
                digest,
                _CREATED,
                f"accepted by {read.holder}; {status.initiative_id} started",
                MANDATE_ACTOR,
                evidence=(
                    _evidence(_INITIATIVE_EVIDENCE, status.initiative_id),
                    _evidence(_WORK_ITEM_EVIDENCE, str(item)),
                ),
            )
        return status.model_copy(
            update={"outcome": OutlineOutcomeType.ACCEPTED, "work_item_id": item}
        )

    @asynccontextmanager
    async def _exclusive(self, key: str) -> AsyncGenerator[None]:
        """Hold a database lock on the key while the caller reads, asks and writes, so a parallel
        call waits and then sees what this one recorded. It is released when the transaction that
        holds it ends. Always take the outline's lock before the programme's."""
        async with self._postgres.transaction() as session:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"{_INTAKE_ROLE}:{key}"},
            )
            yield

    async def record_walking_skeleton_release(
        self, programme: Programme, decided_by: str, merge_reference: str
    ) -> None:
        """A decision owner records that the programme's walking skeleton is released, citing the
        merge that released it. Anyone else is refused and the refusal recorded."""
        slug = programme.config.programme_slug
        async with self._exclusive(slug):
            await self._record_release(slug, decided_by, merge_reference)

    async def _record_release(self, slug: str, decided_by: str, merge_reference: str) -> None:
        created = await self._created(slug)
        if decided_by not in self._wiring.holders or not created:
            raise await self._refuse(
                slug,
                created[0] if created else "none",
                f"{decided_by} cannot record a release (not a decision owner, or nothing started)",
                "RELEASE_NOT_RECORDED",
                403,
            )
        await self._append(
            _section(slug, _RELEASE_ROLE),
            created[0],
            decided_by,
            "released",
            f"released by {merge_reference}",
            (_evidence(_RELEASE_EVIDENCE, merge_reference),),
        )

    async def record_programme_change(
        self, programme: Programme, decided_by: str, reason: str
    ) -> None:
        """A decision owner approves the programme's configuration as read now (changed repos,
        roles, owners or workflow version). Anyone else is refused and the refusal recorded."""
        slug = programme.config.programme_slug
        if decided_by not in self._wiring.holders:
            raise await self._refuse(
                slug,
                slug,
                f"{decided_by} does not hold programme decisions",
                "CHANGE_NOT_DECIDED",
                403,
            )
        config = programme.config.model_dump_json()
        await self._append(
            _section(slug, _CONFIG_ROLE),
            hashlib.sha256(config.encode()).hexdigest(),
            decided_by,
            _APPROVE_CHANGE,
            reason,
            (_evidence(_CONFIG_EVIDENCE, config),),
        )

    # Checks.

    async def _initiative_id(self, slug: str, digest: str, naming: Naming | None) -> str:
        try:
            return initiative_id(slug, digest, naming)
        except OutlineRulesError as error:
            raise await self._refuse(
                slug, digest, str(error), "INITIATIVE_ID_INVALID", 500
            ) from error

    async def _standard(
        self, programme: Programme, digest: str
    ) -> tuple[tuple[str, ...], PinnedContract]:
        """The outline standard at the pinned commit, read through the repository access; if the
        section cannot be parsed nothing is checked, nothing starts and the refusal is recorded."""
        pinned = await self._readiness.pinned_contract(programme)
        try:
            text = await self._repositories.read_file(pinned.repo, STANDARD_PATH, pinned.commit)
            return parse_outline_standard(text), pinned
        except (RepositoryAccessError, OutlineRulesError) as error:
            raise await self._refuse(
                programme.config.programme_slug,
                digest,
                f"the {STANDARD_DOCUMENT} standard cannot be read at {pinned.commit}: {error}",
                "OUTLINE_STANDARD_UNREADABLE",
                500,
            ) from error

    async def _require_may_start(
        self,
        programme: Programme,
        workflow: WorkflowDefinition,
        digest: str,
        own_initiative: str | None = None,
    ) -> None:
        slug = programme.config.programme_slug
        created = await self._created(slug, own_initiative)
        released = bool(created) and bool(
            [
                r
                for r in await self._records(_section(slug, _RELEASE_ROLE))
                if r.actor in self._wiring.holders and r.target_version == created[0]
            ]
        )
        try:
            refusal = walking_skeleton_refusal(workflow, created, released)
        except OutlineRulesError as error:
            raise await self._refuse(
                slug, digest, str(error), "WORKFLOW_UNREADABLE", 500
            ) from error
        if refusal is not None:
            raise await self._refuse(slug, digest, refusal, "SKELETON_NOT_RELEASED", 409)

    async def _require_unchanged(self, programme: Programme, digest: str) -> None:
        """The configuration read now must be the one last recorded, or its change decided."""
        slug = programme.config.programme_slug
        section = _section(slug, _CONFIG_ROLE)
        trusted = [
            r
            for r in await self._records(section)
            if (r.actor == MANDATE_ACTOR and r.choice == _BASELINE)
            or (r.actor in self._wiring.holders and r.choice == _APPROVE_CHANGE)
        ]
        if not trusted:
            config = programme.config.model_dump_json()
            await self._append(
                section,
                slug,
                MANDATE_ACTOR,
                _BASELINE,
                "configuration first seen",
                (_evidence(_CONFIG_EVIDENCE, config),),
            )
            return
        recorded = ProgrammeConfig.model_validate_json(trusted[-1].evidence[0].reference)
        changes = programme_changes(recorded, programme.config)
        if changes:
            raise await self._refuse(
                slug,
                digest,
                "the programme changed without a recorded decision: " + "; ".join(changes),
                "PROGRAMME_CHANGE_NOT_DECIDED",
                409,
            )

    # Reading what the ledger holds.

    async def _status(self, slug: str, digest: str) -> OutlineIntakeResult | None:
        records = [
            r
            for r in await self._records(_section(slug, _INTAKE_ROLE))
            if r.target_version == digest and r.choice in (_ASKED, _CREATED, _DECLINED)
        ]
        asked = next((r for r in records if r.choice == _ASKED), None)
        if asked is None:
            return None
        refs = {e.kind: e.reference for e in asked.evidence}
        issue_id, question_id = refs[_ISSUE_EVIDENCE].split(":")
        initiative, gate = refs[_INITIATIVE_EVIDENCE], UUID(refs[_GATE_EVIDENCE])
        created = [r for r in records if r.choice == _CREATED]
        declined = [r for r in records if r.choice == _DECLINED]
        outcome = OutlineOutcomeType.WAITING
        if created:
            outcome = OutlineOutcomeType.ACCEPTED
        elif declined:
            outcome = OutlineOutcomeType.DECLINED
        return OutlineIntakeResult(
            outcome=outcome,
            initiative_id=initiative,
            submitter=refs.get(_SUBMITTER_EVIDENCE),
            work_item_id=work_item_for(slug, initiative) if created else None,
            gate_id=gate,
            issue_id=issue_id,
            question_id=question_id,
        )

    async def _created(self, slug: str, exclude: str | None = None) -> tuple[str, ...]:
        """The initiatives the programme has started, first one first: those with a created
        record, then any asked initiative whose work item exists with no created record (a start
        whose record did not get written), so a started item always blocks the others. `exclude`
        leaves one initiative out, for the one being settled again."""
        records = await self._records(_section(slug, _INTAKE_ROLE))
        recorded = [
            next(e.reference for e in r.evidence if e.kind == _INITIATIVE_EVIDENCE)
            for r in records
            if r.choice == _CREATED
        ]
        found = list(recorded)
        for record in records:
            if record.choice != _ASKED:
                continue
            initiative = next(
                e.reference for e in record.evidence if e.kind == _INITIATIVE_EVIDENCE
            )
            if initiative in found:
                continue
            async with self._postgres.get_session() as session:
                if await self._items.get(session, work_item_for(slug, initiative)) is not None:
                    found.append(initiative)
        return tuple(i for i in found if i != exclude)

    async def _question(
        self, slug: str, digest: str, issue_id: str, question_id: str
    ) -> PaperclipQuestion:
        for question in await self._paperclip.list_questions(issue_id):
            if question.id == question_id:
                return question
        raise await self._refuse(
            slug, digest, f"question {question_id} is gone", "OUTLINE_QUESTION_MISSING", 409
        )

    async def _record_once(
        self, slug: str, digest: str, reason: str, choice: str = _REFUSED
    ) -> None:
        """Record a refusal (or return) of this outline unless the same one is already there."""
        known = await self._records(_section(slug, _INTAKE_ROLE))
        if not any(
            r.choice == choice and r.target_version == digest and r.reasons == (reason,)
            for r in known
        ):
            await self._record(slug, digest, choice, reason, MANDATE_ACTOR)

    async def _records(self, role: str) -> list[DecisionRecord]:
        async with self._postgres.get_session() as session:
            entries = await self._repository.read_all(session)
        return [
            record
            for entry in entries
            if entry.entry_type == LedgerEntryType.DECISION
            and (record := DecisionRecord.model_validate(entry.payload)).role == role
        ]

    # Writing it.

    async def _refuse(
        self, slug: str, target: str, detail: str, code: str, status_code: int
    ) -> OutlineRefusedError:
        await self._record(slug, target, _REFUSED, detail, MANDATE_ACTOR)
        return OutlineRefusedError(code, detail, status_code)

    async def _record(
        self,
        slug: str,
        target: str,
        choice: str,
        reason: str,
        actor: str,
        evidence: tuple[EvidenceReference, ...] = (),
    ) -> None:
        await self._append(_section(slug, _INTAKE_ROLE), target, actor, choice, reason, evidence)

    async def _append(
        self,
        role: str,
        target: str,
        actor: str,
        choice: str,
        reason: str,
        evidence: tuple[EvidenceReference, ...],
    ) -> None:
        await self._ledger.append_decision(
            DecisionRecord(
                actor=actor,
                role=role,
                rung=RungType.L0,
                options_offered=(
                    DecisionOption(option_id=choice, description=choice),
                    DecisionOption(option_id="other", description="Anything else"),
                ),
                choice=choice,
                reasons=(reason,),
                evidence=evidence,
                target_version=target,
                workflow_version=_WORKFLOW_VERSION,
                model_version=_TYPED_RULE if actor == MANDATE_ACTOR else _IDENTITY_VERSION,
                decided_at=datetime.now(UTC),
            ),
            self._wiring.stamp,
        )


def _evidence(kind: str, reference: str) -> EvidenceReference:
    return EvidenceReference(
        kind=kind, reference=reference, digest=hashlib.sha256(reference.encode()).hexdigest()
    )
