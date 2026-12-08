"""Shared pieces of the role journeys: role cards, real candidate agents, and a recorded hire."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime

from src.business_services.roles.role_service import HIRE_OPTION, RoleService
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.models.gate_models import GateClassType
from src.models.ledger_models import DecisionOption, DecisionRecord, EvidenceReference, RungType
from src.models.role_models import RoleBudget, RoleCard
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

_CANDIDATES: dict[tuple[str, str], str] = {}


@dataclass(frozen=True)
class HireRequest:
    """An agent to hire into a card's role on a programme."""

    agent_id: str
    card: RoleCard
    programme: str


def candidate_agent(desk: AgentDesk, name: str) -> str:
    """A real Paperclip agent that is up for hire (one per name, as it never runs)."""
    key = (desk.identity.company_id, name)
    if key not in _CANDIDATES:
        _CANDIDATES[key] = desk.hire(name, "deciding_role.py")
    return _CANDIDATES[key]


def card_for(role: str, version: int = 1, gates: tuple[GateClassType, ...] = ()) -> RoleCard:
    return RoleCard(
        role=role,
        version=version,
        responsibilities=(f"Do the work of the {role} role",),
        gates_held=gates,
        skills=("review-security",),
        tools=("read-repo",),
        environments=("sandbox",),
        budget=RoleBudget(monthly_limit_cents=5000),
    )


def proposal_for(agent_id: str, card: RoleCard, programme: str = "alpha") -> HireRequest:
    return HireRequest(agent_id=agent_id, card=card, programme=programme)


def role_service(services: Services) -> RoleService:
    return RoleService(services.postgres, services.ledger, services.repository, FleetRepository())


async def hire(service: RoleService, request: HireRequest, board_user: BoardUser) -> str:
    """A role-card hire (the card path, kept until W2-R6b): the board user, a gate holder, hires the
    agent, and the decision is written to the ledger as the hire of the card's role. No running
    code writes one; a persona is hired only by an enrolment."""
    card = request.card
    record = DecisionRecord(
        actor=board_user.user_id,
        role=f"hired:{request.programme}:{card.role}",
        rung=RungType.L0,
        options_offered=(DecisionOption(option_id=HIRE_OPTION, description="Hire the agent"),),
        choice=HIRE_OPTION,
        reasons=("decided by the board user",),
        evidence=(
            EvidenceReference(
                kind="role-card", reference=f"{card.role}@v{card.version}", digest=card.digest()
            ),
            EvidenceReference(
                kind="hiring-request",
                reference=request.agent_id,
                digest=hashlib.sha256(request.agent_id.encode()).hexdigest(),
            ),
        ),
        target_version=request.agent_id,
        workflow_version="hiring/1",
        model_version="recorded-from-source",
        decided_at=datetime.now(UTC),
    )
    await service.record_enrolment(record, STAMP)
    return HIRE_OPTION
