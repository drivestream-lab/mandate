"""Journey: the same outline again never creates a second initiative, a second question or a
second work item, whether it is asked, answered or already accepted; and a declined outline
starts nothing.

Real Paperclip, Postgres and the sandbox meta repo.
"""

import pytest

from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.intake_models import OutlineOutcomeType
from src.models.programme_models import Programme
from tests.journeys.outline_to_initiative.intake_support import (
    answer,
    intake_service,
    outline,
    records,
    submission,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import ScriptedRole, Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = [pytest.mark.req("REQ-13"), pytest.mark.req("REQ-12")]


async def test_the_same_outline_again_makes_no_second_question_or_initiative(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    intake = intake_service(services, postgres, paperclip, repository_access, board_user)
    role = ScriptedRole(desk)
    slug = programme.config.programme_slug
    text = outline("Notifications")
    again = text.replace("\n", "\r\n") + "\n\n"  # same content, other line endings

    first = await intake.submit(programme, submission(text), role)
    repeat = await intake.submit(programme, submission(again), role)
    assert first.outcome is OutlineOutcomeType.ASKED
    assert repeat.outcome is OutlineOutcomeType.WAITING
    assert (repeat.initiative_id, repeat.gate_id, repeat.question_id) == (
        first.initiative_id,
        first.gate_id,
        first.question_id,
    )
    assert role.asked == 1

    answer(board_user, first, text, "accept")
    accepted = await intake.settle(programme, submission(text))
    assert await intake.settle(programme, submission(text)) == accepted
    resubmitted = await intake.submit(programme, submission(again), role)
    assert resubmitted.outcome is OutlineOutcomeType.ACCEPTED
    assert resubmitted.initiative_id == first.initiative_id
    assert resubmitted.work_item_id == accepted.work_item_id
    assert role.asked == 1

    created = [
        r for r in await records(services, f"outline-intake {slug}") if r.choice == "created"
    ]
    assert len(created) == 1
    assert [r.choice for r in await records(services, "intent decision")] == ["accept"]
    async with postgres.get_session() as session:
        assert accepted.work_item_id is not None
        assert await WorkItemRepository().get(session, accepted.work_item_id) is not None


async def test_a_declined_outline_starts_nothing(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    intake = intake_service(services, postgres, paperclip, repository_access, board_user)
    text = outline("Digest emails")
    asked = await intake.submit(programme, submission(text), ScriptedRole(desk))
    answer(board_user, asked, text, "decline")
    declined = await intake.settle(programme, submission(text))
    assert declined.outcome is OutlineOutcomeType.DECLINED and declined.work_item_id is None
    again = await intake.submit(programme, submission(text), ScriptedRole(desk))
    assert again.outcome is OutlineOutcomeType.DECLINED and again.work_item_id is None
    slug = programme.config.programme_slug
    assert [r.choice for r in await records(services, f"outline-intake {slug}")] == [
        "asked",
        "declined",
    ]
