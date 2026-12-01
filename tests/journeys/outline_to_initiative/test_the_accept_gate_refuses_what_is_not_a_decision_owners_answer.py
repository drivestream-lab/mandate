"""Journey: only a decision owner's answer to this outline's own question starts an initiative.
A non-holder's answer, an answer to another outline's question, a settle on an outline never
asked and the submitter answering their own outline each start nothing, and each is recorded.
Two parallel submits make one question and two parallel settles one decision and one initiative.

Real Paperclip, Postgres and the sandbox meta repo.
"""

import asyncio
from uuid import UUID

import pytest

from src.business_services.intake.outline_intake_service import OutlineRefusedError, work_item_for
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.intake_models import OutlineOutcomeType
from src.models.ledger_models import LedgerEntryType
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

pytestmark = [pytest.mark.req("REQ-12"), pytest.mark.req("REQ-13")]


async def _started(postgres: PostgresService, item: UUID) -> bool:
    async with postgres.get_session() as session:
        return await WorkItemRepository().get(session, item) is not None


async def test_an_answer_that_is_not_the_decision_owners_to_this_outline_starts_nothing(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    owner = intake_service(services, postgres, paperclip, repository_access, board_user)
    stranger = intake_service(
        services, postgres, paperclip, repository_access, board_user, holders=frozenset({"other"})
    )
    role = ScriptedRole(desk)
    slug = programme.config.programme_slug
    text, other = outline("Gate one"), outline("Gate two")

    # Settle on an outline that was never asked is refused and recorded.
    with pytest.raises(OutlineRefusedError) as never:
        await owner.settle(programme, submission(text))
    assert never.value.code == "OUTLINE_NOT_ASKED"

    asked = await owner.submit(programme, submission(text), role)
    assert (await owner.settle(programme, submission(text))).outcome is OutlineOutcomeType.WAITING

    # The board user answers, but the service counts someone else as the decision owner.
    answer(board_user, asked, text, "accept")
    waiting = await stranger.settle(programme, submission(text))
    assert waiting.outcome is OutlineOutcomeType.WAITING and waiting.initiative_id is not None
    assert not await _started(postgres, work_item_for(slug, waiting.initiative_id or ""))
    assert await records(services, "intent decision") == []

    refusals = [r.reasons[0] for r in await records(services, f"outline-intake {slug}")]
    assert sum("not from a decision owner" in reason for reason in refusals) == 1

    # Paperclip takes only a question's own id as an answer, so a mismatched id cannot be made
    # live (the pure rule is unit-tested). Another outline's accepted answer starts nothing here.
    again = await owner.submit(programme, submission(other), role)
    still = await owner.settle(programme, submission(other))
    assert still.outcome is OutlineOutcomeType.WAITING
    assert await records(services, "intent decision") == []
    assert not await _started(postgres, work_item_for(slug, again.initiative_id or ""))


async def test_the_submitter_cannot_accept_their_own_outline(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    both = intake_service(
        services,
        postgres,
        paperclip,
        repository_access,
        board_user,
        leads=frozenset({board_user.user_id}),
    )
    text = outline("Own work")
    asked = await both.submit(programme, submission(text, board_user.user_id), ScriptedRole(desk))
    answer(board_user, asked, text, "accept")
    settled = await both.settle(programme, submission(text, board_user.user_id))
    assert settled.outcome is OutlineOutcomeType.WAITING
    assert await records(services, "intent decision") == []
    slug = programme.config.programme_slug
    reasons = [r.reasons[0] for r in await records(services, f"outline-intake {slug}")]
    assert any("cannot accept it" in reason for reason in reasons)
    assert not any(r.choice == "created" for r in await records(services, f"outline-intake {slug}"))


async def test_parallel_submits_and_settles_make_one_question_and_one_initiative(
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
    text = outline("Parallel")
    slug = programme.config.programme_slug

    firsts = await asyncio.gather(
        *(intake.submit(programme, submission(text), role) for _ in range(3))
    )
    assert role.asked == 1
    assert len({(r.gate_id, r.question_id) for r in firsts}) == 1
    assert sorted(r.outcome for r in firsts) == [
        OutlineOutcomeType.ASKED,
        OutlineOutcomeType.WAITING,
        OutlineOutcomeType.WAITING,
    ]
    async with postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    assert [e.entry_type for e in entries].count(LedgerEntryType.SEALED_CALL) == 1

    answer(board_user, firsts[0], text, "accept")
    settled = await asyncio.gather(*(intake.settle(programme, submission(text)) for _ in range(3)))
    assert {r.outcome for r in settled} == {OutlineOutcomeType.ACCEPTED}
    assert len([r for r in await records(services, "intent decision")]) == 1
    created = [
        r for r in await records(services, f"outline-intake {slug}") if r.choice == "created"
    ]
    assert len(created) == 1


@pytest.mark.req("REQ-03")
async def test_two_outlines_settled_in_parallel_start_only_one_before_the_skeleton_is_released(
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
    one, two = outline("Race one"), outline("Race two")

    asked_one = await intake.submit(programme, submission(one), role)
    asked_two = await intake.submit(programme, submission(two), role)
    answer(board_user, asked_one, one, "accept")
    answer(board_user, asked_two, two, "accept")

    settled = await asyncio.gather(
        intake.settle(programme, submission(one)),
        intake.settle(programme, submission(two)),
        return_exceptions=True,
    )
    started = [r for r in settled if not isinstance(r, BaseException)]
    refused = [r for r in settled if isinstance(r, OutlineRefusedError)]
    assert len(started) == 1 and len(refused) == 1
    assert started[0].outcome is OutlineOutcomeType.ACCEPTED
    assert refused[0].code == "SKELETON_NOT_RELEASED"
    created = [
        r for r in await records(services, f"outline-intake {slug}") if r.choice == "created"
    ]
    assert len(created) == 1

    # Once a decision owner records the release, the other outline can start.
    await intake.record_walking_skeleton_release(programme, board_user.user_id, "merge-1")
    waiting_outline = two if started[0].initiative_id == asked_one.initiative_id else one
    later = await intake.settle(programme, submission(waiting_outline))
    assert later.outcome is OutlineOutcomeType.ACCEPTED
