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
from src.models.paperclip_models import NewIssue
from src.models.programme_models import Programme
from src.models.signoff_models import MANDATE_ACTOR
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

    # The assignment the runner made matches the ledger: nothing is escalated for it.
    first = await watch.sweep()
    assert opened.issue_id not in {e.issue_id for e in first.unexplained}

    # A person changes the assignee directly in Paperclip: the next sweep finds it.
    other = candidate_agent(desk, "Step outsider")
    desk.reassign(opened.issue_id, other)
    second = await watch.sweep()
    found = {e.issue_id: e for e in second.unexplained}
    assert opened.issue_id in found and found[opened.issue_id].agent_id == other
    assert (
        f"the ledger assigned {item}:write-spec:1 to {tech_lead}" in found[opened.issue_id].reason
    )

    # It is recorded, and a later sweep does not raise it again.
    assert opened.issue_id not in {e.issue_id for e in (await watch.sweep()).unexplained}
    target = f"{opened.issue_id}:{other}"
    records = await services.ledger.decision_records(MANDATE_ACTOR, UNEXPLAINED_ROLE, target)
    assert len(records) == 1 and records[0].choice == "escalate"

    # An issue assigned by Mandate's agent outside the runner has no ledger entry: escalated too.
    run = await paperclip.open_run(str(item), "outside")
    stray = await paperclip.create_issue(run, str(item), "outside", NewIssue(title="Outside"))
    await paperclip.assign_issue(run, str(item), "outside", stray.id, other)
    third = await watch.sweep()
    assert stray.id in {e.issue_id for e in third.unexplained}
    assert (
        len(
            await services.ledger.decision_records(
                MANDATE_ACTOR, UNEXPLAINED_ROLE, f"{stray.id}:{other}"
            )
        )
        == 1
    )
