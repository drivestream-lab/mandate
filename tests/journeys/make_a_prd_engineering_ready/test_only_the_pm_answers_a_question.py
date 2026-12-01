"""Journey: a product question is asked in Paperclip, and only the PM's answer counts. Anyone
else's answer is refused and recorded, and the question stays open. The question is a record in
the contract's question format."""

import pytest

from src.business_services.readiness.readiness_service import ReadinessRefusedError
from src.business_services.roles.role_service import RefusedError
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from tests.journeys.make_a_prd_engineering_ready.support import (
    OPTIONS,
    PRD_VERSION,
    new_issue,
    open_stage,
    question,
    refusals,
)
from tests.journeys.hire_a_role.support import (
    card_for,
    contract_roles,
    hire,
    proposal_for,
    role_service,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.test_agents.conftest import AgentDesk


@pytest.mark.req("REQ-29")
async def test_an_answer_from_anyone_but_the_pm_is_refused_and_recorded(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
) -> None:
    stage = await open_stage(postgres, paperclip, desk, board_user, repository_access)
    service, item = stage.service, stage.work_item_id
    await service.begin(item, PRD_VERSION, stage.pinned)
    asked = await service.raise_question(
        item,
        PRD_VERSION,
        stage.pinned,
        "alpha",
        stage.issue_id,
        question("fan-out", stage.engineer),
        OPTIONS,
    )
    board_user.answer(stage.issue_id, asked.id, "fan-out", "active")

    # The person who answered is not in the PM role: refused, recorded, still open.
    other = stage.service_for(frozenset({"someone-else"}), frozenset({board_user.user_id}))
    with pytest.raises(ReadinessRefusedError) as refused:
        await other.record_answer(item, PRD_VERSION, "alpha", "fan-out", asked)
    assert refused.value.code == "ONLY_THE_PM_ANSWERS"
    state = await service.state(item, PRD_VERSION)
    assert state.questions[0].question.answer is None
    assert len(await refusals(stage, item)) == 1

    # The PM's own answer is recorded in the question record.
    assert await service.record_answer(item, PRD_VERSION, "alpha", "fan-out", asked) is True
    answered = (await service.state(item, PRD_VERSION)).questions[0].question
    assert answered.answer == "Only active followers"
    assert answered.raiser == stage.engineer and answered.round == 1


@pytest.mark.req("REQ-29")
async def test_only_the_hired_principal_engineer_asks_and_only_the_pm_confirms_blocking(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
) -> None:
    stage = await open_stage(postgres, paperclip, desk, board_user, repository_access)
    service, item = stage.service, stage.work_item_id
    await service.begin(item, PRD_VERSION, stage.pinned)
    with pytest.raises(RefusedError):
        await service.raise_question(
            item,
            PRD_VERSION,
            stage.pinned,
            "alpha",
            stage.issue_id,
            question("q", "stranger"),
            OPTIONS,
        )
    await service.raise_question(
        item,
        PRD_VERSION,
        stage.pinned,
        "alpha",
        stage.issue_id,
        question("q", stage.engineer),
        OPTIONS,
    )
    await service.propose_blocking(item, PRD_VERSION, "alpha", stage.engineer, "q", False)
    # The proposal alone does not release the question.
    assert (await service.state(item, PRD_VERSION)).questions[0].proposed_blocking is False
    assert (await service.state(item, PRD_VERSION)).questions[0].confirmed_blocking is None
    with pytest.raises(ReadinessRefusedError):
        await service.confirm_blocking(item, PRD_VERSION, "alpha", "someone-else", "q", False)
    await service.confirm_blocking(item, PRD_VERSION, "alpha", board_user.user_id, "q", False)
    assert (await service.state(item, PRD_VERSION)).questions[0].confirmed_blocking is False


async def _agent_answer(
    desk: AgentDesk, agent: str, issue_id: str, interaction_id: str, question_id: str
) -> None:
    """Have the scripted agent answer the question as itself, as Paperclip's run would."""
    brief = {
        "issue_id": issue_id,
        "interaction_id": interaction_id,
        "question_id": question_id,
        "option_id": "active",
    }
    work = desk.assign(agent, f"Answer {question_id}", brief)
    assert desk.first_finished_run(agent, work).exit_code == 0


@pytest.mark.req("REQ-29")
async def test_an_agent_hired_as_product_manager_answers_and_any_other_role_is_refused(
    postgres: PostgresService,
    paperclip: PaperclipService,
    desk: AgentDesk,
    board_user: BoardUser,
    repository_access: GitHubRepositoryAccessService,
) -> None:
    stage = await open_stage(postgres, paperclip, desk, board_user, repository_access)
    service, item = stage.service, stage.work_item_id
    roles = role_service(stage.services)
    pm = desk.hire("PM agent", "pm_answerer.py")
    lead = desk.hire("Tech lead agent", "pm_answerer.py")
    raiser_agent = stage.engineer
    for agent, role in ((pm, "product-manager"), (lead, "tech-lead")):
        chosen = await hire(
            roles,
            proposal_for(agent, card_for(role)),
            contract_roles(),
            desk,
            paperclip,
            board_user,
            "hire",
        )
        assert chosen == "hire"
    # No configured PM person: only the hired product manager agent can count.
    agents_only = stage.service_for(frozenset(), frozenset({board_user.user_id}))
    await agents_only.begin(item, PRD_VERSION, stage.pinned)
    by_lead = await agents_only.raise_question(
        item,
        PRD_VERSION,
        stage.pinned,
        "alpha",
        stage.issue_id,
        question("by-lead", raiser_agent),
        OPTIONS,
    )
    other_issue = await new_issue(stage, "pm")
    by_pm = await agents_only.raise_question(
        item,
        PRD_VERSION,
        stage.pinned,
        "alpha",
        other_issue,
        question("by-pm", raiser_agent),
        OPTIONS,
    )

    await _agent_answer(desk, lead, stage.issue_id, by_lead.id, "by-lead")
    with pytest.raises(ReadinessRefusedError) as refused:
        await agents_only.record_answer(item, PRD_VERSION, "alpha", "by-lead", by_lead)
    assert refused.value.code == "ONLY_THE_PM_ANSWERS"
    assert len(await refusals(stage, item)) == 1

    await _agent_answer(desk, pm, other_issue, by_pm.id, "by-pm")
    assert await agents_only.record_answer(item, PRD_VERSION, "alpha", "by-pm", by_pm) is True
    state = await service.state(item, PRD_VERSION)
    questions = {q.question.question_id: q for q in state.questions}
    assert questions["by-pm"].question.answer == "Only active followers"
    assert questions["by-lead"].question.answer is None
