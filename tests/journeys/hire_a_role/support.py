"""Shared pieces of the hiring journeys: the contract's roles, role cards and a real hiring."""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from src.business_services.roles.role_service import (
    RoleService,
    hiring_question_id,
    read_contract_roles,
)
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.infra_services.paperclip_service import PaperclipService
from src.models.gate_models import GateClassType
from src.models.ledger_models import RungType
from src.models.role_models import ContractRoles, HiringProposal, RoleBudget, RoleCard
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, ScriptedRole, Services
from tests.journeys.test_agents.conftest import AgentDesk

CONTRACT_COMMIT = "3a49701611845681cb1aa2f3d7799a368c1da271"
"""The commit prayog-skills v3.0.0-rc.5 points to; the tag itself can move."""
CARD_COMMIT = "e" * 40
_CANDIDATES: dict[tuple[str, str], str] = {}


def contract_roles() -> ContractRoles:
    """The roles of the delivery contract at its pinned commit, read from the prayog-skills clone."""
    clone = Path(
        os.environ.get(
            "MANDATE_PRAYOG_SKILLS_DIR",
            str(Path.home() / "workspace" / "drivestream-lab" / "prayog-skills"),
        )
    )
    shown = subprocess.run(
        ["git", "-C", str(clone), "show", f"{CONTRACT_COMMIT}:delivery-contract.yaml"],
        capture_output=True,
        text=True,
        check=True,
    )
    return read_contract_roles(shown.stdout)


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


def proposal_for(
    agent_id: str, card: RoleCard, programme: str = "alpha", proposer: str = "lead-agent"
) -> HiringProposal:
    return HiringProposal(
        programme=programme,
        agent_id=agent_id,
        agent_name="Candidate",
        proposer=proposer,
        card=card,
        card_commit=CARD_COMMIT,
        reason="The programme needs this role filled",
        rung=RungType.L0,
    )


def role_service(services: Services) -> RoleService:
    return RoleService(
        services.postgres,
        services.non_merge,
        services.ledger,
        services.repository,
        FleetRepository(),
    )


async def hire(
    service: RoleService,
    proposal: HiringProposal,
    roles: ContractRoles,
    desk: AgentDesk,
    paperclip: PaperclipService,
    board_user: BoardUser,
    answer: str,
) -> str | None:
    """Ask the hiring question for real, have the board user answer it, and record the answer."""
    opened, question = await service.open_hiring(
        proposal, roles, ScriptedRole(desk), paperclip, STAMP
    )
    board_user.answer(question.issue_id, question.id, hiring_question_id(proposal), answer)
    answered = await service.read_question(paperclip, question)
    return await service.record_hiring(
        proposal,
        opened.gate_id,
        answered,
        frozenset({board_user.user_id}),
        datetime.now(UTC),
        STAMP,
    )
