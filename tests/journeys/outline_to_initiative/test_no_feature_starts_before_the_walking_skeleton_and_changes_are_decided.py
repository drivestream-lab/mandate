"""Journey: the programme's first initiative is the walking skeleton and no other initiative
starts until it is released (a decision owner records that release); and a changed repo, role,
owner or workflow version stops intake until a decision owner has recorded the change.

Real Paperclip, Postgres and the sandbox meta repo.
"""

import pytest

from src.business_services.intake.outline_intake_service import OutlineRefusedError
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


@pytest.mark.req("REQ-03")
async def test_no_other_initiative_starts_before_the_walking_skeleton_is_released(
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
    skeleton, feature = outline("Walking skeleton"), outline("Follow feed")

    asked = await intake.submit(programme, submission(skeleton), role)
    answer(board_user, asked, skeleton, "accept")
    started = await intake.settle(programme, submission(skeleton))
    assert started.outcome is OutlineOutcomeType.ACCEPTED

    with pytest.raises(OutlineRefusedError) as refused:
        await intake.submit(programme, submission(feature), role)
    assert refused.value.code == "SKELETON_NOT_RELEASED" and role.asked == 1

    # Only a decision owner records the release.
    with pytest.raises(OutlineRefusedError):
        await intake.record_walking_skeleton_release(programme, "somebody-else", "merge-1")
    await intake.record_walking_skeleton_release(programme, board_user.user_id, "merge-1")
    later = await intake.submit(programme, submission(feature), role)
    assert later.outcome is OutlineOutcomeType.ASKED and role.asked == 2
    assert later.initiative_id != started.initiative_id
    slug = programme.config.programme_slug
    assert [r.actor for r in await records(services, f"walking-skeleton-release {slug}")] == [
        board_user.user_id
    ]


@pytest.mark.req("REQ-04")
async def test_a_changed_programme_stops_intake_until_the_change_is_a_recorded_decision(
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
    first = await intake.submit(programme, submission(outline("Baseline")), role)
    assert first.outcome is OutlineOutcomeType.ASKED

    owners = programme.config.decision_owners.model_copy(update={"intent": "someone-new"})
    config = programme.config.model_copy(
        update={"repos": (*programme.config.repos, "extra-repo"), "decision_owners": owners}
    )
    changed = programme.model_copy(update={"config": config})

    with pytest.raises(OutlineRefusedError) as refused:
        await intake.submit(changed, submission(outline("After the change")), role)
    assert refused.value.code == "PROGRAMME_CHANGE_NOT_DECIDED"
    assert "repos" in refused.value.message and "owners" in refused.value.message
    assert role.asked == 1

    with pytest.raises(OutlineRefusedError):
        await intake.record_programme_change(changed, "somebody-else", "add a repo")
    await intake.record_programme_change(changed, board_user.user_id, "add a repo, new owner")
    after = await intake.submit(changed, submission(outline("After the change")), role)
    assert after.outcome is OutlineOutcomeType.ASKED and role.asked == 2
    slug = programme.config.programme_slug
    assert [r.actor for r in await records(services, f"programme-config {slug}")] == [
        "mandate[app]",
        board_user.user_id,
    ]
