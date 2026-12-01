"""Journey: only the programme lead submits an outline; one that lacks sections comes back naming
each gap and nothing starts; one that meets the standard is put to the decision owner, whose
acceptance (after the deciding role's call is sealed) creates the initiative on the pinned
workflow.

Real Paperclip, Postgres and the sandbox meta repo; the standard is read from the pinned
prayog-skills release through the production repository access.
"""

import re

import pytest

from src.business_services.intake.outline_intake_service import OutlineRefusedError, work_item_for
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.intake_models import OutlineOutcomeType
from src.models.ledger_models import LedgerEntryType
from src.models.programme_models import Programme
from src.models.work_item_models import WorkItemStateType
from tests.journeys.outline_to_initiative.intake_support import (
    LEAD,
    answer,
    intake_service,
    outline,
    records,
    submission,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import ScriptedRole, Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = [
    pytest.mark.req("REQ-10"),
    pytest.mark.req("REQ-11"),
    pytest.mark.req("REQ-12"),
]


async def test_only_the_lead_submits_and_a_failing_outline_comes_back_with_its_gaps(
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

    # Someone who is not the lead is refused and the refusal is recorded; nothing is asked.
    with pytest.raises(OutlineRefusedError) as refused:
        await intake.submit(programme, submission(outline(), "somebody-else"), role)
    assert refused.value.code == "NOT_THE_LEAD" and role.asked == 0
    assert [r.choice for r in await records(services, f"outline-intake {slug}")] == ["refused"]

    # The lead's outline lacks two sections: it comes back naming each, and nothing starts.
    lacking = outline(without=("Success measure", "Non goals"))
    returned = await intake.submit(programme, submission(lacking), role)
    assert returned.outcome is OutlineOutcomeType.RETURNED
    assert returned.gaps == ("success-measure", "non-goals")
    assert returned.initiative_id is None and role.asked == 0
    async with postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    assert LedgerEntryType.SEALED_CALL not in {e.entry_type for e in entries}

    # Resubmitted with the gaps filled, it is put to the decision owner with the call sealed first.
    complete = outline()
    asked = await intake.submit(programme, submission(complete), role)
    assert asked.outcome is OutlineOutcomeType.ASKED and role.asked == 1
    assert asked.initiative_id is not None
    assert re.fullmatch(r"[a-z][a-z0-9-]{0,19}", asked.initiative_id)
    item = work_item_for(slug, asked.initiative_id)
    async with postgres.get_session() as session:
        assert await WorkItemRepository().get(session, item) is None
        entries = await services.repository.read_all(session)
    kinds = [
        "sealed" if e.entry_type == LedgerEntryType.SEALED_CALL else str(e.payload.get("choice"))
        for e in entries
    ]
    assert kinds.index("sealed") < kinds.index("asked")
    questions = await paperclip.list_questions(asked.issue_id or "")
    assert [q.id for q in questions] == [asked.question_id]
    submitted = [
        r for r in await records(services, f"outline-intake {slug}") if r.choice == "asked"
    ]
    assert [(e.kind, e.reference) for e in submitted[0].evidence if e.kind == "submitter"] == [
        ("submitter", LEAD)
    ]

    # The decision owner accepts: the decision is recorded under them and the initiative starts
    # on the pinned workflow at the entrypoint of the outline step.
    answer(board_user, asked, complete, "accept")
    accepted = await intake.settle(programme, submission(complete))
    assert accepted.outcome is OutlineOutcomeType.ACCEPTED
    assert accepted.initiative_id == asked.initiative_id and accepted.work_item_id == item
    async with postgres.get_session() as session:
        record = await WorkItemRepository().get(session, item)
    assert record is not None and record.state is WorkItemStateType.RUNNING
    assert record.contract_tag == programme.config.workflow.version
    decided = [r for r in await records(services, "intent decision")]
    assert [(r.actor, r.choice) for r in decided] == [(board_user.user_id, "accept")]
