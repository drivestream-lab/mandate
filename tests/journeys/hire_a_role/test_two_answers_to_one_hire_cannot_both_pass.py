"""Journey: two callers recording the answer to one hiring proposal at the same moment cannot both
pass: one decision is written and the other caller is refused.

Real Paperclip (a person answers the question), Postgres and the ledger.
"""

import asyncio
from datetime import UTC, datetime

import pytest

from src.business_services.roles.role_service import (
    HIRE_OPTION,
    PROPOSAL_EVIDENCE,
    RefusedError,
    hiring_question_id,
)
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.role_models import RefusalReasonType
from tests.journeys.hire_a_role.support import (
    candidate_agent,
    card_for,
    contract_roles,
    proposal_for,
    role_service,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, ScriptedRole, Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-08")


async def test_two_concurrent_recordings_of_one_hire_write_one_decision(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    agent = candidate_agent(desk, "Concurrent hire")
    proposal = proposal_for(agent, card_for("tech-lead"))
    opened, question = await service.open_hiring(
        proposal, contract_roles(), ScriptedRole(desk), paperclip, STAMP
    )
    board_user.answer(question.issue_id, question.id, hiring_question_id(proposal), HIRE_OPTION)
    answered = await service.read_question(paperclip, question)
    holders = frozenset({board_user.user_id})

    outcomes = await asyncio.gather(
        *(
            service.record_hiring(
                proposal, opened.gate_id, answered, holders, datetime.now(UTC), STAMP
            )
            for _ in range(4)
        ),
        return_exceptions=True,
    )

    assert [o for o in outcomes if o == HIRE_OPTION] == [HIRE_OPTION]
    refused = [o for o in outcomes if isinstance(o, RefusedError)]
    assert len(refused) == 3
    assert {r.reason for r in refused} == {RefusalReasonType.ALREADY_DECIDED}
    async with postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    decisions = [
        record
        for record in (
            DecisionRecord.model_validate(e.payload)
            for e in entries
            if e.entry_type == LedgerEntryType.DECISION
        )
        if any(item.kind == PROPOSAL_EVIDENCE for item in record.evidence)
    ]
    assert len(decisions) == 1 and decisions[0].choice == HIRE_OPTION
