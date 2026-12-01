"""Journey: an initiative whose work item started but whose issue copy failed (so no created
record was written) still blocks every other outline until the walking skeleton is released, and
settling the same outline again completes its record.

Real Paperclip, Postgres and the sandbox meta repo. A GitHub failure cannot be forced live, so
the issue copy dependency is one that fails.
"""

import pytest

from src.business_services.github.issue_copy_service import IssueCopyService
from src.models.contract_models import PinnedContract
from src.models.issue_copy_models import IssueCopy, IssueCopyItem
from src.business_services.intake.outline_intake_service import OutlineRefusedError, work_item_for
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

pytestmark = pytest.mark.req("REQ-03")


class _FailingIssueCopies(IssueCopyService):
    """An issue copy service whose GitHub side is down."""

    def __init__(self) -> None:
        pass

    async def sync(
        self, programme: Programme, pinned: PinnedContract, item: IssueCopyItem
    ) -> IssueCopy:
        raise RuntimeError("GitHub is down")


async def test_a_started_item_with_no_record_still_blocks_the_other_outlines(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    working = intake_service(services, postgres, paperclip, repository_access, board_user)
    broken = intake_service(
        services,
        postgres,
        paperclip,
        repository_access,
        board_user,
        issue_copies=_FailingIssueCopies(),
    )
    role = ScriptedRole(desk)
    slug = programme.config.programme_slug
    first, other = outline("Mirror first"), outline("Mirror other")
    asked_first = await working.submit(programme, submission(first), role)
    asked_other = await working.submit(programme, submission(other), role)
    answer(board_user, asked_first, first, "accept")
    answer(board_user, asked_other, other, "accept")

    # The work item starts, then the issue copy fails: no created record.
    with pytest.raises(RuntimeError):
        await broken.settle(programme, submission(first))
    item = work_item_for(slug, asked_first.initiative_id or "")
    async with postgres.get_session() as session:
        assert await WorkItemRepository().get(session, item) is not None
    intake_records = await records(services, f"outline-intake {slug}")
    assert not [r for r in intake_records if r.choice == "created"]

    # Nothing else starts while that item is unreleased.
    with pytest.raises(OutlineRefusedError) as refused:
        await working.settle(programme, submission(other))
    assert refused.value.code == "SKELETON_NOT_RELEASED"
    other_item = work_item_for(slug, asked_other.initiative_id or "")
    async with postgres.get_session() as session:
        assert await WorkItemRepository().get(session, other_item) is None

    # Settling the same outline again completes its record; the other still waits.
    retried = await working.settle(programme, submission(first))
    assert retried.outcome is OutlineOutcomeType.ACCEPTED
    created = [
        r for r in await records(services, f"outline-intake {slug}") if r.choice == "created"
    ]
    assert len(created) == 1
    with pytest.raises(OutlineRefusedError):
        await working.settle(programme, submission(other))
