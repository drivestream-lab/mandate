"""Journey: the lead stops a work item cleanly, with the reason and who, and nothing moves it after.

Real Temporal, Paperclip, Postgres and the sandbox meta repo; the contract is the pinned release.
"""

import pytest
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.workflows.step_rules import StepRefusedError
from src.engine.workflows.step_workflow import StepWorkflow
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.programme_models import Programme
from src.models.step_models import StepRunStateType, StopRequest
from src.models.work_item_models import WorkItemStateType, WorkItemStop
from tests.journeys.journey_support import StackAddresses
from tests.journeys.outline_to_initiative.support import (
    hire_into,
    result,
    running_worker,
    signal_result,
    start_item,
    step_runner,
    until,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-26")


async def test_the_lead_stops_an_item_with_a_reason_and_nothing_moves_it_after(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
) -> None:
    services = Services(postgres)
    await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )

    async with running_worker(runner, journey_stack) as (client, queue):
        item, handle = await start_item(client, queue, programme, "development")
        await until(handle, lambda p: p.node == "write-spec" and p.issue_id is not None)
        await handle.signal(
            StepWorkflow.stop, StopRequest(reason="scope withdrawn by the board", stopped_by="lead")
        )
        ended = await handle.result()

    assert ended.state is StepRunStateType.STOPPED and ended.node == "write-spec"
    async with postgres.get_session() as session:
        record = await WorkItemRepository().get(session, item)
    assert record is not None
    assert record.state is WorkItemStateType.STOPPED
    assert (record.stop_reason, record.stopped_by) == ("scope withdrawn by the board", "lead")

    # A second stop changes nothing, and a result for the stopped item is refused.
    assert not await runner.stop_work_item(
        WorkItemStop(work_item_id=item, reason="again", stopped_by="someone")
    )
    with pytest.raises(StepRefusedError, match="scope withdrawn by the board"):
        await runner.finish_step(programme, item, 1, result("write-spec", "any", "any"))
    async with postgres.get_session() as session:
        again = await WorkItemRepository().get(session, item)
    assert again is not None and again.stop_reason == "scope withdrawn by the board"


async def test_a_stop_during_a_transition_prevents_the_next_step_and_keeps_the_first_reason(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
) -> None:
    services = Services(postgres)
    tech_lead = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    await hire_into(services, programme, "quality-engineer", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )

    async with running_worker(runner, journey_stack) as (client, queue):
        item, handle = await start_item(client, queue, programme, "development")
        opened = await until(handle, lambda p: p.node == "write-spec" and p.issue_id is not None)
        paths = (f"docs/spec/{item}/spec.md", f"docs/spec/{item}/manifest.yaml")
        # The result and two stops arrive together: the item moves on only if no stop is in.
        await signal_result(
            handle, result("write-spec", opened.issue_id, tech_lead, paths_found=paths)
        )
        await handle.signal(
            StepWorkflow.stop, StopRequest(reason="first reason", stopped_by="lead")
        )
        await handle.signal(
            StepWorkflow.stop, StopRequest(reason="second reason", stopped_by="someone")
        )
        ended = await handle.result()

    assert ended.state is StepRunStateType.STOPPED
    assert ended.node == "write-tests"  # reached, never opened
    async with postgres.get_session() as session:
        record = await WorkItemRepository().get(session, item)
        entries = await services.repository.read_all(session)
    assert record is not None
    assert (record.stop_reason, record.stopped_by) == ("first reason", "lead")
    targets = [e.payload.get("target_version") for e in entries]
    assert f"{item}:write-tests:1" not in targets
    with pytest.raises(StepRefusedError, match="first reason"):
        await runner.open_step(programme, item, "write-tests", 1)
