"""Journey: an assignment that was changed directly in Paperclip, or made outside the runner, is
found by the sweep, escalated and recorded once.

Real Paperclip (the board changes the assignee, as a person could), Postgres and the sandbox meta
repo. The ledger is the only record of who each step was assigned to.
"""

from datetime import timedelta
from uuid import uuid4

import pytest

from src.business_services.runner.assignment_watch_service import UNEXPLAINED_ROLE
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.paperclip_models import NewIssue
from src.models.programme_models import Programme
from tests.journeys.hire_a_role.support import candidate_agent
from tests.journeys.outline_to_initiative.support import (
    assignment_watch,
    hire_into,
    step_runner,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-21")


async def test_an_assignment_the_ledger_cannot_explain_is_escalated_once(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    holders = frozenset({board_user.user_id})
    tech_lead = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    runner = step_runner(services, postgres, paperclip, repository_access, holders)
    watch = assignment_watch(services, paperclip, holders, timedelta(hours=1))
    item = uuid4()
    await runner.start_work_item(programme, item, "development")
    opened = await runner.open_step(programme, item, "write-spec", 1)
    assert opened.issue_id is not None and opened.agent_id == tech_lead
    opened_description = (await paperclip.get_issue(opened.issue_id)).description or ""

    # The assignment the runner made matches the ledger: nothing is escalated for it.
    first = await watch.sweep()
    assert opened.issue_id not in {e.issue_id for e in first.unexplained}

    # A person changes the assignee directly in Paperclip: the next sweep finds it.
    other = candidate_agent(desk, "Step outsider")
    desk.reassign(opened.issue_id, other)
    second = await watch.sweep()
    found = {e.issue_id: e for e in second.unexplained}
    assert opened.issue_id in found and found[opened.issue_id].agent_id == other
    assert "assigned by user" in found[opened.issue_id].reason

    # It is raised once, and a sweep with no new change does not raise it again.
    assert opened.issue_id not in {e.issue_id for e in (await watch.sweep()).unexplained}

    # A change back to the recorded agent and away again, between two sweeps, is two more.
    desk.reassign(opened.issue_id, tech_lead)
    desk.reassign(opened.issue_id, other)
    again = [e for e in (await watch.sweep()).unexplained if e.issue_id == opened.issue_id]
    assert [e.agent_id for e in again] == [tech_lead, other]

    # An issue the board filed and assigned to a hired agent is not Mandate's: escalated.
    board_issue = desk.assign(tech_lead, "Filed at the board", {"note": "not a step"})
    assert board_issue in {e.issue_id for e in (await watch.sweep()).unexplained}

    # An issue Mandate's agent filed and assigned outside the runner has no ledger entry.
    run = await paperclip.open_run(str(item), "outside")
    stray = await paperclip.create_issue(run, str(item), "outside", NewIssue(title="Outside"))
    await paperclip.assign_issue(run, str(item), "outside", stray.id, other)
    assert stray.id in {e.issue_id for e in (await watch.sweep()).unexplained}

    # A second Mandate issue that copies the step's description is not the issue the ledger
    # recorded, so it is not explained even though Mandate assigned it to the recorded agent.
    copy = await paperclip.create_issue(
        run, str(item), "copy", NewIssue(title="Copy", description=opened_description)
    )
    await paperclip.assign_issue(run, str(item), "copy", copy.id, tech_lead)
    found_copy = {e.issue_id: e for e in (await watch.sweep()).unexplained}
    assert copy.id in found_copy and "did not assign" in found_copy[copy.id].reason

    # An assignee that no assigning entry set (checked out as another agent) is not explained.
    desk.check_out(opened.issue_id, tech_lead)
    current = [
        e
        for e in (await watch.sweep()).unexplained
        if e.issue_id == opened.issue_id and "last assigning entry" in e.reason
    ]
    assert [e.agent_id for e in current] == [tech_lead]

    # The first escalation is in the ledger once.
    records = await _escalations(services, opened.issue_id)
    assert len(records) >= 3 and {r.choice for r in records} == {"escalate"}


async def _escalations(services: Services, issue_id: str) -> list[DecisionRecord]:
    """Every escalation recorded for an issue, one per assignment change."""
    async with services.postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    records = [
        DecisionRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION
    ]
    return [
        r
        for r in records
        if r.role == UNEXPLAINED_ROLE and r.target_version.startswith(f"{issue_id}:")
    ]
