"""Journey: hiring an agent into a role is a Paperclip question, sealed first, decided by a person
at its rung and recorded in the ledger with the card version it was decided on.

Runs on the journey stack: a real Postgres, the pinned Paperclip with a scripted deciding role,
and the board user answering as a person. Role names come from the pinned delivery contract.
"""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from src.business_services.roles.role_service import (
    RefusedError,
    RoleCardInvalidError,
    hiring_question_id,
)
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.gate_models import GateClassType
from src.models.ledger_models import DecisionRecord, LedgerEntryType, RungType, SealedCallRecord
from src.models.paperclip_models import InteractionStatusType
from src.models.role_models import HiringProposal, RefusalReasonType, RoleAssignment
from tests.journeys.hire_a_role.support import (
    candidate_agent,
    card_for,
    contract_roles,
    hire,
    proposal_for,
    role_service,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, ScriptedRole, Services
from tests.journeys.test_agents.conftest import AgentDesk


@pytest.mark.req("REQ-05")
async def test_a_role_card_is_versioned_and_must_name_a_role_of_the_contract(
    postgres: PostgresService, paperclip: PaperclipService, desk: AgentDesk
) -> None:
    services = Services(postgres)
    service = role_service(services)
    roles = contract_roles()
    agent = candidate_agent(desk, "Security candidate")

    first, second = card_for("security-engineer", 1), card_for("security-engineer", 2)
    assert first.digest() != second.digest()
    with pytest.raises(ValidationError):
        card_for("security-engineer", 0)

    # A role the contract does not name, and a gate on a role that is not a decider, are refused
    # before anything is sealed or asked.
    for bad in (
        card_for("wizard"),
        card_for("security-engineer", gates=(GateClassType.DESIGN,)),
    ):
        with pytest.raises(RoleCardInvalidError):
            await service.open_hiring(
                proposal_for(agent, bad), roles, ScriptedRole(desk), paperclip, STAMP
            )
    assert await services.entry_types() == []
    assert "security-engineer" in roles.names and "design-decider" in roles.deciders


@pytest.mark.req("REQ-06")
async def test_hiring_is_sealed_first_decided_by_a_person_and_recorded(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    roles = contract_roles()
    card = card_for("security-engineer")
    proposal = proposal_for(candidate_agent(desk, "Security candidate"), card)

    opened, question = await service.open_hiring(
        proposal, roles, ScriptedRole(desk), paperclip, STAMP
    )

    # The deciding role's call is in the ledger, and the question waits for a person.
    assert await services.entry_types() == [LedgerEntryType.SEALED_CALL]
    assert question.status is InteractionStatusType.PENDING
    assert card.digest() in opened.brief_body and "security-engineer" in opened.brief_body
    holders = frozenset({board_user.user_id})
    now = datetime.now(UTC)
    assert (
        await service.record_hiring(proposal, opened.gate_id, question, holders, now, STAMP) is None
    )
    assert await service.assignments(holders) == ()

    # An answer from someone who does not hold the decision records nothing.
    board_user.answer(question.issue_id, question.id, hiring_question_id(proposal), "hire")
    answered = await service.read_question(paperclip, question)
    stranger = frozenset({"someone-else"})
    assert (
        await service.record_hiring(proposal, opened.gate_id, answered, stranger, now, STAMP)
        is None
    )
    assert await services.entry_types() == [LedgerEntryType.SEALED_CALL]

    # The holder's answer is recorded once, with the holder, the rung and the card version.
    choice = await service.record_hiring(proposal, opened.gate_id, answered, holders, now, STAMP)
    assert choice == "hire"
    assert await services.entry_types() == [LedgerEntryType.SEALED_CALL, LedgerEntryType.DECISION]
    async with postgres.get_session() as session:
        stored = (await services.repository.read_all(session))[-1]
    record = DecisionRecord.model_validate(stored.payload)
    assert record.actor == board_user.user_id and record.rung is RungType.L0
    assert record.evidence[0].digest == card.digest()
    assert record.target_version == proposal.agent_id
    assert await service.assignments(holders) == (
        RoleAssignment(
            agent_id=proposal.agent_id,
            programme="alpha",
            role="security-engineer",
            card_digest=card.digest(),
        ),
    )
    assert (await services.ledger.verify()).is_intact

    # Deciding the same proposal again is refused and recorded once, however often it is tried.
    for _ in range(2):
        with pytest.raises(RefusedError) as again:
            await service.record_hiring(proposal, opened.gate_id, answered, holders, now, STAMP)
        assert again.value.reason is RefusalReasonType.ALREADY_DECIDED
    assert await services.decisions_by("mandate[app]") == 1


@pytest.mark.req("REQ-06")
async def test_a_declined_hire_is_recorded_and_places_nobody(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    proposal = proposal_for(candidate_agent(desk, "Security candidate"), card_for("sre"))

    choice = await hire(service, proposal, contract_roles(), desk, paperclip, board_user, "decline")

    assert choice == "decline"
    assert await services.entry_types() == [LedgerEntryType.SEALED_CALL, LedgerEntryType.DECISION]
    assert await service.assignments(frozenset({board_user.user_id})) == ()


@pytest.mark.req("REQ-06")
async def test_the_proposer_cannot_decide_its_own_hire(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    agent = candidate_agent(desk, "Security candidate")
    proposal = proposal_for(agent, card_for("quality-engineer"), proposer=board_user.user_id)
    opened, question = await service.open_hiring(
        proposal, contract_roles(), ScriptedRole(desk), paperclip, STAMP
    )
    board_user.answer(question.issue_id, question.id, hiring_question_id(proposal), "hire")
    answered = await service.read_question(paperclip, question)
    holders = frozenset({board_user.user_id})

    reasons: list[RefusalReasonType] = []
    for _ in range(2):
        with pytest.raises(RefusedError) as refused:
            await service.record_hiring(
                proposal, opened.gate_id, answered, holders, datetime.now(UTC), STAMP
            )
        reasons.append(refused.value.reason)
    assert set(reasons) == {RefusalReasonType.SELF_DECISION}
    assert await service.assignments(holders) == ()
    assert await services.entry_types() == [LedgerEntryType.SEALED_CALL, LedgerEntryType.DECISION]
    assert await services.decisions_by("mandate[app]") == 1


@pytest.mark.req("REQ-06")
async def test_the_agent_hired_cannot_decide_its_own_hire(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    # The hired agent is the identity that answers.
    proposal = proposal_for(board_user.user_id, card_for("platform-engineer"))
    opened, question = await service.open_hiring(
        proposal, contract_roles(), ScriptedRole(desk), paperclip, STAMP
    )
    board_user.answer(question.issue_id, question.id, hiring_question_id(proposal), "hire")
    answered = await service.read_question(paperclip, question)
    holders = frozenset({board_user.user_id})

    reasons: list[RefusalReasonType] = []
    for _ in range(2):
        with pytest.raises(RefusedError) as refused:
            await service.record_hiring(
                proposal, opened.gate_id, answered, holders, datetime.now(UTC), STAMP
            )
        reasons.append(refused.value.reason)
    assert set(reasons) == {RefusalReasonType.SELF_DECISION}
    assert await service.assignments(holders) == ()
    assert await services.decisions_by("mandate[app]") == 1


@pytest.mark.req("REQ-06")
async def test_an_answer_to_one_hire_cannot_place_a_different_agent(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    asked = proposal_for(candidate_agent(desk, "Security candidate"), card_for("code-reviewer"))
    other = proposal_for(candidate_agent(desk, "Never hired"), card_for("code-reviewer"))
    opened, question = await service.open_hiring(
        asked, contract_roles(), ScriptedRole(desk), paperclip, STAMP
    )
    board_user.answer(question.issue_id, question.id, hiring_question_id(asked), "hire")
    answered = await service.read_question(paperclip, question)
    holders = frozenset({board_user.user_id})

    reasons: list[RefusalReasonType] = []
    for _ in range(2):
        with pytest.raises(RefusedError) as refused:
            await service.record_hiring(
                other, opened.gate_id, answered, holders, datetime.now(UTC), STAMP
            )
        reasons.append(refused.value.reason)
    assert set(reasons) == {RefusalReasonType.QUESTION_MISMATCH}
    assert await service.assignments(holders) == ()
    assert await services.decisions_by("mandate[app]") == 1
    # The same answer still places the agent it was asked about.
    assert (
        await service.record_hiring(
            asked, opened.gate_id, answered, holders, datetime.now(UTC), STAMP
        )
        == "hire"
    )


@pytest.mark.req("REQ-06")
async def test_a_re_proposed_hire_gets_a_fresh_sealed_call_and_a_fresh_answer(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    roles = contract_roles()
    agent = candidate_agent(desk, "Security candidate")
    holders = frozenset({board_user.user_id})
    first = proposal_for(agent, card_for("tech-lead"))
    again = proposal_for(agent, card_for("tech-lead"))
    assert (first.agent_id, first.programme, first.card) == (
        again.agent_id,
        again.programme,
        again.card,
    )

    # The first proposal is declined.
    assert await hire(service, first, roles, desk, paperclip, board_user, "decline") == "decline"
    assert await service.assignments(holders) == ()

    # The same agent, role, programme and card are proposed again: a new gate, a new sealed call
    # and a new question, not the old answered one.
    opened, question = await service.open_hiring(again, roles, ScriptedRole(desk), paperclip, STAMP)
    assert await services.entry_types() == [
        LedgerEntryType.SEALED_CALL,
        LedgerEntryType.DECISION,
        LedgerEntryType.SEALED_CALL,
    ]
    assert question.status is InteractionStatusType.PENDING
    assert hiring_question_id(first) != hiring_question_id(again)

    # Nothing is recorded from the pending question, and the old answer never counts for it.
    now = datetime.now(UTC)
    assert await service.record_hiring(again, opened.gate_id, question, holders, now, STAMP) is None
    assert await service.assignments(holders) == ()

    board_user.answer(question.issue_id, question.id, hiring_question_id(again), "hire")
    answered = await service.read_question(paperclip, question)
    with pytest.raises(RefusedError) as stale:
        await service.record_hiring(first, opened.gate_id, answered, holders, now, STAMP)
    assert stale.value.reason is RefusalReasonType.QUESTION_MISMATCH
    assert await service.assignments(holders) == ()

    assert (
        await service.record_hiring(again, opened.gate_id, answered, holders, now, STAMP) == "hire"
    )
    assert [item.agent_id for item in await service.assignments(holders)] == [agent]
    assert (await services.ledger.verify()).is_intact


async def _gate_of(services: Services, proposal: HiringProposal) -> UUID:
    """The gate of the latest sealed call, which is the one opened for the latest proposal."""
    async with services.postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    sealed = [e for e in entries if e.entry_type == LedgerEntryType.SEALED_CALL]
    return SealedCallRecord.model_validate(sealed[-1].payload).gate_id


@pytest.mark.req("REQ-06")
async def test_an_old_answer_replayed_against_a_later_gate_changes_nothing(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    service = role_service(services)
    roles = contract_roles()
    agent = candidate_agent(desk, "Security candidate")
    holders = frozenset({board_user.user_id})
    first = proposal_for(agent, card_for("principal-engineer"))
    second = proposal_for(agent, card_for("principal-engineer"))

    # P1 is decided hire, then the re-proposal P2 is decided decline.
    old_gate, old_question = await service.open_hiring(
        first, roles, ScriptedRole(desk), paperclip, STAMP
    )
    board_user.answer(old_question.issue_id, old_question.id, hiring_question_id(first), "hire")
    old_answer = await service.read_question(paperclip, old_question)
    now = datetime.now(UTC)
    assert await service.record_hiring(first, old_gate.gate_id, old_answer, holders, now, STAMP)
    assert await hire(service, second, roles, desk, paperclip, board_user, "decline") == "decline"
    assert await service.assignments(holders) == ()
    before = await services.entry_types()
    later_gate = await _gate_of(services, second)

    # P1's old answer replayed against P2's gate is refused, recorded once, and places nobody.
    for _ in range(2):
        with pytest.raises(RefusedError) as replay:
            await service.record_hiring(first, later_gate, old_answer, holders, now, STAMP)
        assert replay.value.reason is RefusalReasonType.QUESTION_MISMATCH
    assert await service.assignments(holders) == ()
    assert await services.entry_types() == [*before, LedgerEntryType.DECISION]
    assert await services.decisions_by("mandate[app]") == 1
    assert (await services.ledger.verify()).is_intact
