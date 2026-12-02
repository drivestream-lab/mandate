"""Journey: a step assigned to an agent that has no run on it within the policy time is escalated
and recorded once.

Real Paperclip, Postgres and sandbox meta repo. The policy time is short (the configured minimum);
Paperclip is told not to wake the agent, so it never runs for the issue.
"""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest

from src.business_services.runner.assignment_watch_service import STALLED_ROLE
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import MIN_STALL_SECONDS
from src.models.programme_models import Programme
from src.models.signoff_models import MANDATE_ACTOR
from tests.journeys.assignment_watch.support import (
    assign_step,
    assignment_watch,
    hire_into,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-21")


async def test_an_assigned_step_that_does_not_start_is_escalated_once(
    postgres: PostgresService,
    paperclip: PaperclipService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    holders = frozenset({board_user.user_id})
    agent = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user, "-idle")
    desk.stop_waking(agent)
    watch = assignment_watch(services, paperclip, holders, timedelta(seconds=MIN_STALL_SECONDS))
    item = uuid4()
    issue_id = await assign_step(services, paperclip, item, "write-spec", 1, "tech-lead", agent)

    # Inside the policy time nothing is stalled.
    assert issue_id not in {e.issue_id for e in (await watch.sweep()).stalled}

    await asyncio.sleep(MIN_STALL_SECONDS + 2)
    stalled = {e.issue_id: e for e in (await watch.sweep()).stalled}
    assert issue_id in stalled and f"{item}:write-spec:1" in stalled[issue_id].reason

    # Recorded once: the next sweep does not raise it again.
    assert issue_id not in {e.issue_id for e in (await watch.sweep()).stalled}
    records = await services.ledger.decision_records(
        MANDATE_ACTOR, STALLED_ROLE, f"{item}:write-spec:1:{agent}"
    )
    assert len(records) == 1 and records[0].choice == "escalate"


async def test_an_agent_that_is_woken_and_runs_is_not_escalated(
    postgres: PostgresService,
    paperclip: PaperclipService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    holders = frozenset({board_user.user_id})
    agent = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user, "-awake")
    watch = assignment_watch(services, paperclip, holders, timedelta(seconds=MIN_STALL_SECONDS))
    item = uuid4()
    issue_id = await assign_step(services, paperclip, item, "write-spec", 1, "tech-lead", agent)

    # Paperclip wakes the agent on the assignment, and its run starts.
    for _ in range(60):
        runs = await paperclip.list_issue_runs(issue_id)
        if any(run.agent_id == agent and run.started_at is not None for run in runs):
            break
        await asyncio.sleep(1)
    else:
        raise AssertionError("the agent's run did not start")

    await asyncio.sleep(MIN_STALL_SECONDS + 2)
    report = await watch.sweep()
    assert issue_id not in {e.issue_id for e in report.stalled}
    assert issue_id not in {e.issue_id for e in report.unexplained}
