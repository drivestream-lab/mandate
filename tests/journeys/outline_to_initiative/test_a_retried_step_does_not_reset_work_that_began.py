"""Journey: opening a step again after its issue has moved on does not reset the issue to a todo
or wake the agent a second time.

Real Paperclip, Postgres and the sandbox meta repo; the step is driven through the service the
workflow's activities call, so the same step can be opened twice.
"""

from uuid import uuid4

import pytest

from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.paperclip_models import IssueStatusType
from src.models.programme_models import Programme
from tests.journeys.outline_to_initiative.support import hire_into, step_runner
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-21")


async def _status_changes_by_mandate(paperclip: PaperclipService, issue_id: str) -> int:
    """How many times Mandate's agent changed the issue's status (once, backlog to todo)."""
    log = await paperclip.list_issue_activity(issue_id)
    return sum(
        1
        for entry in log
        if entry.action == "issue.updated"
        and "'status':" in str(entry.details.get("changes"))
        and (entry.actor_type, entry.actor_id) == ("agent", paperclip.agent_id)
    )


async def test_a_step_opened_again_keeps_the_status_its_issue_reached(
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
    await runner.start_work_item(programme, item, "development")
    first = await runner.open_step(programme, item, "write-spec", 1)
    assert first.issue_id is not None and first.agent_id == tech_lead
    # Handed over as a todo, so Paperclip woke the agent.
    assert (await paperclip.get_issue(first.issue_id)).status is not IssueStatusType.BACKLOG

    desk.set_status(first.issue_id, "in_progress")
    assert await _status_changes_by_mandate(paperclip, first.issue_id) == 1
    again = await runner.open_step(programme, item, "write-spec", 1)

    assert again == first
    issue = await paperclip.get_issue(first.issue_id)
    assert issue.status is IssueStatusType.IN_PROGRESS and issue.assignee_agent_id == tech_lead
    # Mandate's agent changed the status once, to hand the issue over, and not on the retry.
    assert await _status_changes_by_mandate(paperclip, first.issue_id) == 1
