"""Roles and hiring.

Hiring an agent into a role is a design decision asked as a Paperclip question, with the deciding
role's call sealed in the ledger first, decided by a holder at the proposal's rung, and recorded
in the ledger under that holder. What the ledger says is the only record of who is hired where:
an agent acts only in a role it was hired into, on the programme it was hired for. Anything else
is refused and the refusal is recorded. Only people and role agents hold gates; a deterministic
check supplies evidence and never decides. Mandate compares typed facts here; it judges nothing.
"""

import hashlib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from uuid import UUID

import yaml
from injector import inject
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.gates.non_merge_decision_service import NonMergeDecisionService
from src.business_services.gates.sealed_call_service import DecidingRoleCallSource
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.engine.gates.non_merge_rules import decision_from_answer
from src.engine.kernel.idempotency_key import derive_idempotency_key
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import BriefOption, GateBrief, GateClassType, OpenedGate
from src.models.kernel_models import VersionStamp
from src.models.fleet_models import FleetEnrolledRecord
from src.models.ledger_models import (
    CorrectionRecord,
    DecisionOption,
    DecisionRecord,
    EvidenceReference,
    LedgerEntryType,
    RungType,
    SealedCallRecord,
    StoredLedgerEntry,
)
from src.models.paperclip_models import InteractionStatusType, NewIssue, PaperclipQuestion
from src.models.role_models import (
    AgentAction,
    ContractRoles,
    GateHolderClaim,
    HiringProposal,
    HolderType,
    RefusalReasonType,
    RoleAssignment,
    RoleCard,
)

HIRE_OPTION = "hire"
DECLINE_OPTION = "decline"
HIRING_QUESTION_ID = "hiring"
ROLE_CARD_EVIDENCE = "role-card"
PROPOSAL_EVIDENCE = "hiring-proposal"
_WORKFLOW_VERSION = "hiring/1"
_HIRED = "hired"
_REFUSED_ACTOR = "mandate[app]"
_REFUSED_ROLE = "role boundary"


class RoleCardInvalidError(BaseAppException):
    """A role card or hiring proposal does not fit the delivery contract. Nothing is asked."""

    def __init__(self, detail: str) -> None:
        super().__init__(code="ROLE_CARD_INVALID", message=detail, status_code=422)


class ContractRolesUnreadableError(BaseAppException):
    """The delivery contract has no readable `roles` block: the work stops (no default)."""

    def __init__(self) -> None:
        super().__init__(
            code="CONTRACT_ROLES_UNREADABLE",
            message="the delivery contract has no readable roles block",
            status_code=500,
        )


class RefusedError(BaseAppException):
    """An action or gate claim was refused, and the refusal is in the ledger."""

    def __init__(self, reason: RefusalReasonType, detail: str) -> None:
        super().__init__(code=f"REFUSED_{reason.value.upper()}", message=detail, status_code=403)
        self.reason = reason


class _ContractFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    roles: ContractRoles


def read_contract_roles(contract_text: str) -> ContractRoles:
    """The roles the delivery contract names. A contract without them stops the work."""
    try:
        return _ContractFile.model_validate(yaml.safe_load(contract_text)).roles
    except (yaml.YAMLError, ValidationError) as error:
        raise ContractRolesUnreadableError() from error


def check_proposal(proposal: HiringProposal, roles: ContractRoles) -> None:
    """Refuse a proposal whose role is not in the contract, or whose card gives a gate to a role
    the contract does not make a decider."""
    card = proposal.card
    if card.role not in roles.names:
        raise RoleCardInvalidError(f"{card.role} is not a role in the delivery contract")
    if card.gates_held and card.role not in roles.deciders:
        raise RoleCardInvalidError(f"{card.role} is not a decider, so its card holds no gate")


def hiring_brief(proposal: HiringProposal) -> GateBrief:
    """The design-gate brief for a hire, with the card pinned as evidence by its digest."""
    card = proposal.card
    return GateBrief(
        gate_class=GateClassType.DESIGN,
        title=f"Hire {proposal.agent_name} as {card.role} on {proposal.programme}",
        what_is_decided=(
            f"Whether {proposal.agent_name} fills the {card.role} role (card version "
            f"{card.version}) on {proposal.programme}"
        ),
        options=(
            BriefOption(
                option_id=HIRE_OPTION,
                description="Hire the agent into the role",
                impact="It may act in this role on this programme, and only there",
            ),
            BriefOption(
                option_id=DECLINE_OPTION,
                description="Do not hire",
                impact="It stays outside the programme",
            ),
        ),
        recommendation=HIRE_OPTION,
        recommendation_reason=proposal.reason,
        head_sha=proposal.card_commit,
        evidence=(
            EvidenceReference(
                kind=ROLE_CARD_EVIDENCE,
                reference=f"{card.role}@v{card.version}",
                digest=card.digest(),
            ),
        ),
        after_signoff="The decision is recorded and the agent acts in the role from then on",
    )


def hiring_question_id(proposal: HiringProposal) -> str:
    """The id of the question asked for this proposal: an answer carries it, so an answer to one
    hire cannot be recorded for another proposal, agent, role, programme or card."""
    card = proposal.card
    bound = f"{proposal.proposal_id}|{proposal.programme}|{proposal.agent_id}|{card.role}|{card.digest()}"
    return f"{HIRING_QUESTION_ID}-{hashlib.sha256(bound.encode()).hexdigest()[:24]}"


def question_was_asked_for(
    proposal: HiringProposal, gate_id: UUID, question: PaperclipQuestion
) -> bool:
    """True when the question was opened for this proposal at this gate: its idempotency key is
    derived from the proposal and the gate, so a question of another proposal or gate differs."""
    expected = derive_idempotency_key(str(proposal.proposal_id), f"decision:{gate_id}:question")
    return question.idempotency_key == expected.value


def hired_key(programme: str, role: str) -> str:
    """The role a hiring decision is recorded under."""
    return f"{_HIRED}:{programme}:{role}"


ENROLMENT_EVIDENCE = "enrolment"
"""The evidence kind of a hire an enrolment recorded; its reference is the onboarding id."""


def _is_hiring_decision(
    record: DecisionRecord,
    programme: str,
    role: str,
    holders: frozenset[str],
    enrolments: Mapping[str, tuple[str, str]],
    enrolled: Mapping[str, frozenset[tuple[str, str]]],
) -> bool:
    """A hiring decision carries the role card as evidence and was made by a gate holder, or is the
    hire of an enrolment that is ready: its onboarding is on this programme, was registered by the
    very person the decision names (the registrant is the one who hired, KD's design), and its
    `fleet_enrolled` entry lists this agent in this role. The decision's own claims are not enough.
    """
    if not any(item.kind == ROLE_CARD_EVIDENCE for item in record.evidence):
        return False
    if record.actor in holders:
        return True
    return any(
        item.kind == ENROLMENT_EVIDENCE
        and enrolments.get(item.reference) == (programme, record.actor)
        and (record.target_version, role) in enrolled.get(item.reference, frozenset())
        for item in record.evidence
    )


def _enrolled_agents(entries: Sequence[StoredLedgerEntry]) -> dict[str, frozenset[tuple[str, str]]]:
    """Each enrolment's agents and roles, as its `fleet_enrolled` entry recorded them."""
    found: dict[str, frozenset[tuple[str, str]]] = {}
    for entry in entries:
        if entry.entry_type == LedgerEntryType.FLEET_ENROLLED:
            record = FleetEnrolledRecord.model_validate(entry.payload)
            found[str(record.onboarding_id)] = frozenset(
                (agent.agent_id, agent.role) for agent in record.agents
            )
    return found


def current_assignments(
    entries: Sequence[StoredLedgerEntry],
    holders: frozenset[str],
    enrolments: Mapping[str, tuple[str, str]] | None = None,
) -> tuple[RoleAssignment, ...]:
    """Who is hired where: the latest hiring decision per agent, programme and role, in ledger
    order, counts when it says hire. A correction replaces the decision it corrects. Only a
    decision that cites a role card and was made by a holder counts; any other entry whose role
    looks like a hiring is ignored."""
    latest: dict[tuple[str, str, str], tuple[str, str]] = {}
    enrolled = _enrolled_agents(entries)
    for entry in sorted(entries, key=lambda item: item.sequence):
        if entry.entry_type == LedgerEntryType.DECISION:
            record = DecisionRecord.model_validate(entry.payload)
        elif entry.entry_type == LedgerEntryType.CORRECTION:
            record = CorrectionRecord.model_validate(entry.payload).corrected_decision
        else:
            continue
        parts = record.role.split(":")
        if (
            len(parts) == 3
            and parts[0] == _HIRED
            and _is_hiring_decision(record, parts[1], parts[2], holders, enrolments or {}, enrolled)
        ):
            card = next(item for item in record.evidence if item.kind == ROLE_CARD_EVIDENCE)
            latest[(record.target_version, parts[1], parts[2])] = (record.choice, card.digest)
    return tuple(
        RoleAssignment(agent_id=agent, programme=programme, role=role, card_digest=digest)
        for (agent, programme, role), (choice, digest) in latest.items()
        if choice == HIRE_OPTION
    )


def refusal_for_action(
    action: AgentAction, assignments: tuple[RoleAssignment, ...]
) -> tuple[RefusalReasonType, str] | None:
    """None when the agent is hired into this role on this programme, else why not."""
    mine = [item for item in assignments if item.agent_id == action.agent_id]
    if any(item.programme == action.programme and item.role == action.role for item in mine):
        return None
    if not mine:
        return RefusalReasonType.NOT_HIRED, "the agent is not hired into any role"
    if any(item.role == action.role for item in mine):
        return (
            RefusalReasonType.OUTSIDE_PROGRAMME,
            f"the agent is hired as {action.role} on other programmes, not {action.programme}",
        )
    return (
        RefusalReasonType.OUTSIDE_ROLE,
        f"the agent is not hired as {action.role} on {action.programme}",
    )


def refusal_for_gate_claim(
    claim: GateHolderClaim,
    assignments: tuple[RoleAssignment, ...],
    roles: ContractRoles,
    holders: frozenset[str],
    cards: Sequence[RoleCard],
) -> tuple[RefusalReasonType, str] | None:
    """None for a configured holder, or a role agent hired into a decider role on the programme
    whose card (the one the hire was decided on) holds this gate class. The claimed type is only
    a label: a person is checked against the holders, never taken at their word."""
    if claim.holder_type is HolderType.PERSON:
        if claim.holder_id in holders:
            return None
        return RefusalReasonType.NOT_A_HOLDER, "the claimant is not a configured holder"
    if claim.holder_type is HolderType.DETERMINISTIC_CHECK:
        return (
            RefusalReasonType.CHECK_CANNOT_DECIDE,
            "a deterministic check supplies evidence and never holds a gate",
        )
    held = [
        item
        for item in assignments
        if item.agent_id == claim.holder_id and item.programme == claim.programme
    ]
    if not held:
        return RefusalReasonType.NOT_HIRED, "the agent is not hired on this programme"
    deciders = [item for item in held if item.role in roles.deciders]
    if not deciders:
        return (
            RefusalReasonType.ROLE_HOLDS_NO_GATES,
            "the agent's roles on this programme are not deciders",
        )
    for item in deciders:
        for card in cards:
            if (
                card.role == item.role
                and card.digest() == item.card_digest
                and claim.gate_class in card.gates_held
            ):
                return None
    return (
        RefusalReasonType.GATE_CLASS_NOT_HELD,
        f"the agent's role card does not hold {claim.gate_class.value} gates",
    )


class RoleService(BaseBusinessService):
    """Hires agents into roles, and keeps them inside the role and programme they were hired for."""

    @inject
    def __init__(
        self,
        postgres_service: PostgresService,
        non_merge: NonMergeDecisionService,
        ledger: LedgerAppendService,
        ledger_repository: LedgerRepository,
        fleet: FleetRepository,
    ) -> None:
        super().__init__()
        self._fleet = fleet
        self._postgres = postgres_service
        self._non_merge = non_merge
        self._ledger = ledger
        self._repository = ledger_repository

    async def open_hiring(
        self,
        proposal: HiringProposal,
        roles: ContractRoles,
        source: DecidingRoleCallSource,
        paperclip: PaperclipService,
        stamp: VersionStamp,
    ) -> tuple[OpenedGate, PaperclipQuestion]:
        """Seal the deciding role's call, then ask the hiring question in Paperclip. Not awaited."""
        check_proposal(proposal, roles)
        brief = hiring_brief(proposal)
        work_item_id = proposal.proposal_id
        run = await paperclip.open_run(str(work_item_id), "hire-issue")
        issue = await paperclip.create_issue(
            run, str(work_item_id), "hire-issue", NewIssue(title=f"{brief.title} ({work_item_id})")
        )
        return await self._non_merge.ask_in_paperclip(
            work_item_id, brief, issue.id, hiring_question_id(proposal), source, paperclip, stamp
        )

    async def read_question(
        self, paperclip: PaperclipService, asked: PaperclipQuestion
    ) -> PaperclipQuestion:
        """The question as Paperclip holds it now, picked by its id and never by position."""
        for question in await paperclip.list_questions(asked.issue_id):
            if question.id == asked.id:
                return question
        raise RoleCardInvalidError(f"question {asked.id} is not on its issue")

    async def record_hiring(
        self,
        proposal: HiringProposal,
        gate_id: UUID,
        question: PaperclipQuestion,
        holders: frozenset[str],
        decided_at: datetime,
        stamp: VersionStamp,
    ) -> str | None:
        """Write the holder's answer to the ledger, once. Returns the choice, or None while the
        question is open or answered by someone who does not hold the decision."""
        if question.status is not InteractionStatusType.ANSWERED:
            return None
        question_id = hiring_question_id(proposal)
        target = (
            f"{proposal.agent_id}:{proposal.programme}:{proposal.card.role}:"
            f"{question.id}:{gate_id}"
        )
        answered: set[str] = set()
        if question.result is not None:
            answered = {item.question_id for item in question.result.answers}
        if (
            question_id not in answered
            or not question_was_asked_for(proposal, gate_id, question)
            or not await self._sealed_for(gate_id, proposal)
        ):
            detail = "the answer is not to the question asked for this hire"
            await self._record_refusal_once(target, f"{detail} (gate {gate_id})", stamp)
            raise RefusedError(RefusalReasonType.QUESTION_MISMATCH, detail)
        read = decision_from_answer(question, question_id, holders)
        if read is None:
            return None
        card = proposal.card
        record = DecisionRecord(
            actor=read.holder,
            role=hired_key(proposal.programme, card.role),
            rung=proposal.rung,
            options_offered=(
                DecisionOption(option_id=HIRE_OPTION, description="Hire the agent into the role"),
                DecisionOption(option_id=DECLINE_OPTION, description="Do not hire"),
            ),
            choice=read.option_id,
            reasons=(f"decided by {read.holder} on hiring gate {gate_id}",),
            evidence=(
                EvidenceReference(
                    kind=ROLE_CARD_EVIDENCE,
                    reference=f"{card.role}@v{card.version}",
                    digest=card.digest(),
                ),
                EvidenceReference(
                    kind=PROPOSAL_EVIDENCE,
                    reference=str(proposal.proposal_id),
                    digest=hashlib.sha256(str(proposal.proposal_id).encode()).hexdigest(),
                ),
            ),
            target_version=proposal.agent_id,
            workflow_version=_WORKFLOW_VERSION,
            model_version="recorded-from-source",
            decided_at=decided_at,
        )
        # One decision per proposal: the look-up and the write share one transaction under the
        # proposal's lock, so two answers racing on the same proposal cannot both pass.
        async with self._postgres.transaction() as session:
            await self._repository.lock_subject(session, f"hiring:{proposal.proposal_id}")
            decided = await self._decided_in(session, proposal)
            own_hire = read.holder in (proposal.proposer, proposal.agent_id)
            if not decided and not own_hire:
                await self._ledger.append_decision_in(session, record, stamp)
        if decided:
            detail = "this proposal already has a decision; a new hire needs a new proposal"
            await self._record_refusal_once(target, f"{detail} (gate {gate_id})", stamp)
            raise RefusedError(RefusalReasonType.ALREADY_DECIDED, detail)
        if own_hire:
            detail = "nobody decides on their own hire: the proposer and the agent hired never do"
            await self._record_refusal_once(
                target, f"{detail} ({read.holder} answered hiring gate {gate_id})", stamp
            )
            raise RefusedError(RefusalReasonType.SELF_DECISION, detail)
        return read.option_id

    async def record_enrolment(self, record: DecisionRecord, stamp: VersionStamp) -> None:
        """Record a hire made by enrolment from the fleet catalogue: no question is asked and no
        deciding role is called, because the contract fixes the roles. A repeat that says the same
        writes nothing."""
        await self._ledger.record_decision_once(record, stamp, "the enrolment changed")

    async def assignments(self, holders: frozenset[str]) -> tuple[RoleAssignment, ...]:
        """Who is hired where, read from the ledger alone, trusting only the holders' decisions."""
        async with self._postgres.get_session() as session:
            return current_assignments(
                await self._repository.read_all(session),
                holders,
                await self._fleet.ready_enrolments(session),
            )

    async def require_in_role(
        self, action: AgentAction, holders: frozenset[str], stamp: VersionStamp
    ) -> None:
        """Let an agent act in its own role and programme; refuse and record anything else."""
        refusal = refusal_for_action(action, await self.assignments(holders))
        if refusal is not None:
            await self._record_refusal(
                f"{action.agent_id}:{action.programme}:{action.role}",
                f"{refusal[1]} (action: {action.activity})",
                stamp,
            )
            raise RefusedError(refusal[0], refusal[1])

    async def require_may_hold_gate(
        self,
        claim: GateHolderClaim,
        roles: ContractRoles,
        holders: frozenset[str],
        cards: Sequence[RoleCard],
        stamp: VersionStamp,
    ) -> None:
        """Let only a configured holder, or a role agent hired as a decider whose card holds the
        gate class, hold a gate; refuse and record the rest."""
        refusal = refusal_for_gate_claim(
            claim, await self.assignments(holders), roles, holders, cards
        )
        if refusal is not None:
            await self._record_refusal(
                f"{claim.holder_id}:{claim.programme}:{claim.gate_class.value}",
                f"{refusal[1]} ({claim.holder_type.value} claimed a {claim.gate_class.value} gate)",
                stamp,
            )
            raise RefusedError(refusal[0], refusal[1])

    async def _decided_in(self, session: AsyncSession, proposal: HiringProposal) -> bool:
        """True when the ledger holds a hiring decision, or a correction, for this proposal."""
        entries = await self._repository.read_all(session)
        for entry in entries:
            if entry.entry_type == LedgerEntryType.DECISION:
                record = DecisionRecord.model_validate(entry.payload)
            elif entry.entry_type == LedgerEntryType.CORRECTION:
                record = CorrectionRecord.model_validate(entry.payload).corrected_decision
            else:
                continue
            if any(
                item.kind == PROPOSAL_EVIDENCE and item.reference == str(proposal.proposal_id)
                for item in record.evidence
            ):
                return True
        return False

    async def _sealed_for(self, gate_id: UUID, proposal: HiringProposal) -> bool:
        """True when a call was sealed for this gate on this proposal's card commit."""
        async with self._postgres.get_session() as session:
            entry = await self._repository.find_by_type_and_gate(
                session, LedgerEntryType.SEALED_CALL, gate_id
            )
        if entry is None:
            return False
        return SealedCallRecord.model_validate(entry.payload).head_sha == proposal.card_commit

    async def _record_refusal_once(self, target: str, reason: str, stamp: VersionStamp) -> None:
        """Record a refusal for this target unless the ledger already holds one."""
        if await self._ledger.decision_records(_REFUSED_ACTOR, _REFUSED_ROLE, target):
            return
        await self._record_refusal(target, reason, stamp)

    async def _record_refusal(self, target: str, reason: str, stamp: VersionStamp) -> None:
        await self._ledger.append_decision(
            DecisionRecord(
                actor=_REFUSED_ACTOR,
                role=_REFUSED_ROLE,
                rung=RungType.L0,
                options_offered=(
                    DecisionOption(option_id="permit", description="Let it proceed"),
                    DecisionOption(option_id="refuse", description="Refuse it"),
                ),
                choice="refuse",
                reasons=(reason,),
                evidence=(),
                target_version=target,
                workflow_version=_WORKFLOW_VERSION,
                model_version="typed-rule",
                decided_at=datetime.now(UTC),
            ),
            stamp,
        )
