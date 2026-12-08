"""Journey: an agent acts only in the role and programme it was hired into. Everything else is
refused, and the refusal is in the ledger.

The agents are real Paperclip agents. Their hires are role-card hires a gate holder's decision
writes to the ledger (the card path, kept until W2-R6b deletes it): no running code writes them.
That a hire by enrolment is placed is proved in tests/journeys/enrol_a_fleet.
"""

import pytest

from src.business_services.roles.role_service import RefusedError
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.role_models import AgentAction, RefusalReasonType
from tests.journeys.hire_a_role.support import (
    candidate_agent,
    card_for,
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
    choice = await hire(service, proposal, board_user)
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
