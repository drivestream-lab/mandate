"""Journey: running a step twice has one effect, and a changed hire is a new recorded assignment.

Real Paperclip, Postgres and the sandbox meta repo; the steps are driven through the service the
workflow's activities call, so the same step can be run twice.
"""

from uuid import UUID, uuid4

import pytest

from src.business_services.roles.role_service import DECLINE_OPTION
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import CorrectionRecord, DecisionRecord, LedgerEntryType
from src.models.programme_models import Programme
from tests.journeys.outline_to_initiative.support import (
    decide_hire,
    hire_into,
    result,
    step_runner,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-21")


async def _assignment_entries(services: Services, target: str) -> list[str]:
    """The ledger entry types that decide this step's assignment, oldest first."""
    async with services.postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    found: list[str] = []
    for entry in entries:
        if entry.entry_type == LedgerEntryType.DECISION:
            record = DecisionRecord.model_validate(entry.payload)
        elif entry.entry_type == LedgerEntryType.CORRECTION:
            record = CorrectionRecord.model_validate(entry.payload).corrected_decision
        else:
            continue
        if record.role == "step-assignment" and record.target_version == target:
            found.append(entry.entry_type)
    return found


async def test_opening_and_finishing_a_step_twice_has_one_effect(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    tech_lead = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    item = uuid4()

    started = await runner.start_work_item(programme, item, "development")
    assert started == await runner.start_work_item(programme, item, "development")
    first = await runner.open_step(programme, item, started.node, 1)
    again = await runner.open_step(programme, item, started.node, 1)

    assert first == again and first.issue_id is not None and first.agent_id == tech_lead
    assert (await paperclip.get_issue(first.issue_id)).assignee_agent_id == tech_lead
    assert await _assignment_entries(services, f"{item}:write-spec:1") == ["decision"]

    paths = (f"docs/spec/{item}/spec.md", f"docs/spec/{item}/manifest.yaml")
    done = result("write-spec", first.issue_id, tech_lead, paths_found=paths)
    moved = await runner.finish_step(programme, item, 1, done)
    assert moved == await runner.finish_step(programme, item, 1, done)
    assert moved.next_node == "write-tests"
    async with postgres.get_session() as session:
        stored = await WorkItemRepository().artifacts(session, item)
    assert sorted(a.artifact_name for a in stored) == ["spec", "work-manifest"]


async def test_a_changed_hire_is_a_new_recorded_assignment_and_the_old_agent_is_refused(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    old = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user, " A")
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    item: UUID = uuid4()
    await runner.start_work_item(programme, item, "development")
    first = await runner.open_step(programme, item, "write-spec", 1)
    assert first.agent_id == old and first.issue_id is not None

    await decide_hire(
        services, programme, "tech-lead", old, desk, paperclip, board_user, DECLINE_OPTION
    )
    new = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user, " B")
    second = await runner.open_step(programme, item, "write-spec", 1)

    assert second.agent_id == new and second.issue_id == first.issue_id
    assert (await paperclip.get_issue(first.issue_id)).assignee_agent_id == new
    assert await _assignment_entries(services, f"{item}:write-spec:1") == ["decision", "correction"]
    paths = (f"docs/spec/{item}/spec.md", f"docs/spec/{item}/manifest.yaml")
    refused = await runner.finish_step(
        programme, item, 1, result("write-spec", first.issue_id, old, paths_found=paths)
    )
    assert refused.next_node is None and f"not to {old}" in (refused.refused or "")
    accepted = await runner.finish_step(
        programme, item, 1, result("write-spec", first.issue_id, new, paths_found=paths)
    )
    assert accepted.next_node == "write-tests"
