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
    open_stage,
    question,
    refusals,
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
