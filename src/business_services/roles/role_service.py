"""Who is hired where.

An agent is hired by enrolment: the fleet records one decision per member, naming its persona.
What the ledger says is the only record of who is hired where: an agent acts only in a role it was
hired into, on the programme it was hired for. Anything else is refused and the refusal is
recorded. Mandate compares typed facts here; it judges nothing.
"""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from injector import inject

from src.business_services.base_business_service import BaseBusinessService
from src.business_services.ledger.ledger_append_service import LedgerAppendService
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.database.postgres.repository.ledger.ledger_repository import LedgerRepository
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.postgres_service import PostgresService
from src.models.fleet_models import FleetEnrolledRecord
from src.models.kernel_models import VersionStamp
from src.models.ledger_models import (
    CorrectionRecord,
    DecisionOption,
    DecisionRecord,
    LedgerEntryType,
    RungType,
    StoredLedgerEntry,
)
from src.models.role_models import AgentAction, RefusalReasonType, RoleAssignment

HIRE_OPTION = "hire"
ROLE_CARD_EVIDENCE = "role-card"
PERSONA_EVIDENCE = "persona"
ENROLMENT_EVIDENCE = "enrolment"
"""The evidence kind of a hire an enrolment recorded; its reference is the onboarding id."""
_WORKFLOW_VERSION = "hiring/1"
_HIRED = "hired"
_REFUSED_ACTOR = "mandate[app]"
_REFUSED_ROLE = "role boundary"


class RefusedError(BaseAppException):
    """An action was refused, and the refusal is in the ledger."""

    def __init__(self, reason: RefusalReasonType, detail: str) -> None:
        super().__init__(code=f"REFUSED_{reason.value.upper()}", message=detail, status_code=403)
        self.reason = reason


def _is_hiring_decision(
    record: DecisionRecord,
    programme: str,
    role: str,
    holders: frozenset[str],
    enrolments: Mapping[str, tuple[str, str]],
    enrolled: Mapping[str, frozenset[tuple[str, str]]],
) -> bool:
    """A hiring decision counts in one of two ways. A gate holder's decision that cites a role card
    counts (the card path, kept until W2-R6b deletes it with the reviewers switch-over). A persona
    is hired only by an enrolment: its decision cites persona evidence, its onboarding is on this
    programme, was registered by the very person the decision names, and its `fleet_enrolled`
    entry lists this agent in this role. The decision's own claims are not enough, and a holder's
    word never places a persona.
    """
    if record.actor in holders and any(item.kind == ROLE_CARD_EVIDENCE for item in record.evidence):
        return True
    if not any(item.kind == PERSONA_EVIDENCE for item in record.evidence):
        return False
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
    holder's decision that cites a role card (until W2-R6b) or the hire of a ready enrolment counts;
    any other entry whose role looks like a hiring is ignored."""
    latest: dict[tuple[str, str, str], tuple[str, str | None]] = {}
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
            card = next((i for i in record.evidence if i.kind == ROLE_CARD_EVIDENCE), None)
            latest[(record.target_version, parts[1], parts[2])] = (
                record.choice,
                None if card is None else card.digest,
            )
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


class RoleService(BaseBusinessService):
    """Hires agents into roles, and keeps them inside the role and programme they were hired for."""

    @inject
    def __init__(
        self,
        postgres_service: PostgresService,
        ledger: LedgerAppendService,
        ledger_repository: LedgerRepository,
        fleet: FleetRepository,
    ) -> None:
        super().__init__()
        self._fleet = fleet
        self._postgres = postgres_service
        self._ledger = ledger
        self._repository = ledger_repository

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
