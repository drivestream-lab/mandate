"""Journey: an agent acts only in the role and programme it was hired into, and only people and
role agents hold gates. Everything else is refused, and the refusal is in the ledger.

Hires are real: a Paperclip question answered by the board user and recorded in the ledger.
"""

import pytest

from src.business_services.roles.role_service import RefusedError
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import GateClassType
from src.models.role_models import (
    AgentAction,
    GateHolderClaim,
    HolderType,
    RefusalReasonType,
)
from tests.journeys.hire_a_role.support import (
    candidate_agent,
    card_for,
    contract_roles,
    hire,
    proposal_for,
    role_service,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

_MANDATE = "mandate[app]"


@pytest.mark.req("REQ-08")
async def test_an_agent_acting_outside_its_role_or_programme_is_refused_and_recorded(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    hired = candidate_agent(desk, "Security candidate")
    unhired = candidate_agent(desk, "Never hired")
    proposal = proposal_for(hired, card_for("security-engineer"))
    choice = await hire(service, proposal, contract_roles(), desk, paperclip, board_user, "hire")
    assert choice == "hire"
    holders = frozenset({board_user.user_id})
    before = len(await services.entry_types())

    # In its own role and programme the agent proceeds, and nothing is recorded.
    await service.require_in_role(
        AgentAction(agent_id=hired, programme="alpha", role="security-engineer", activity="review"),
        holders,
        STAMP,
    )
    assert len(await services.entry_types()) == before

    cases = (
        (hired, "alpha", "tech-lead", RefusalReasonType.OUTSIDE_ROLE),
        (hired, "beta", "security-engineer", RefusalReasonType.OUTSIDE_PROGRAMME),
        (unhired, "alpha", "security-engineer", RefusalReasonType.NOT_HIRED),
    )  # fmt: skip
    for number, (agent, programme, role, reason) in enumerate(cases, start=1):
        action = AgentAction(agent_id=agent, programme=programme, role=role, activity="merge")
        with pytest.raises(RefusedError) as refused:
            await service.require_in_role(action, holders, STAMP)
        assert refused.value.reason is reason
        assert len(await services.entry_types()) == before + number
        assert await services.decisions_by(_MANDATE) == number


@pytest.mark.req("REQ-09")
async def test_only_people_and_role_agents_hold_gates(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    roles = contract_roles()
    reviewer = candidate_agent(desk, "Security candidate")
    decider = candidate_agent(desk, "Design decider candidate")
    reviewer_card = card_for("security-engineer")
    decider_card = card_for("design-decider", gates=(GateClassType.DESIGN,))
    cards = (reviewer_card, decider_card)
    for agent, card in ((reviewer, reviewer_card), (decider, decider_card)):
        choice = await hire(
            service, proposal_for(agent, card), roles, desk, paperclip, board_user, "hire"
        )
        assert choice == "hire"

    holders = frozenset({board_user.user_id})

    def claim(
        holder: str, kind: HolderType, gate: GateClassType = GateClassType.DESIGN
    ) -> GateHolderClaim:
        return GateHolderClaim(
            holder_id=holder, holder_type=kind, programme="alpha", gate_class=gate
        )

    async def require(attempt: GateHolderClaim) -> None:
        await service.require_may_hold_gate(attempt, roles, holders, cards, STAMP)

    # A configured holder, and a role agent hired as a decider for that gate class, hold the gate.
    await require(claim(board_user.user_id, HolderType.PERSON))
    await require(claim(decider, HolderType.ROLE_AGENT))
    assert await services.decisions_by(_MANDATE) == 0

    refused = (
        (claim("policy-scan", HolderType.DETERMINISTIC_CHECK), RefusalReasonType.CHECK_CANNOT_DECIDE),
        (claim(reviewer, HolderType.ROLE_AGENT), RefusalReasonType.ROLE_HOLDS_NO_GATES),
        (claim("stranger", HolderType.ROLE_AGENT), RefusalReasonType.NOT_HIRED),
        (claim(decider, HolderType.PERSON), RefusalReasonType.NOT_A_HOLDER),
        (
            claim(decider, HolderType.ROLE_AGENT, GateClassType.INTENT),
            RefusalReasonType.GATE_CLASS_NOT_HELD,
        ),
    )  # fmt: skip
    for number, (attempt, reason) in enumerate(refused, start=1):
        with pytest.raises(RefusedError) as error:
            await require(attempt)
        assert error.value.reason is reason
        assert await services.decisions_by(_MANDATE) == number
    assert (await services.ledger.verify()).is_intact
