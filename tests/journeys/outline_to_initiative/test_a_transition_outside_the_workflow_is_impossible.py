"""Journey: nothing moves a work item outside the pinned workflow, or hands a step to an agent
the ledger does not show hired into the role, or lets an item finish on another contract.

Real Temporal, Paperclip, Postgres and the sandbox meta repo; the contract is the pinned release.
"""

from uuid import uuid4

import pytest
from temporalio.client import WorkflowFailureError

from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.workflows.step_rules import StepRefusedError
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.programme_models import Programme
from src.models.work_item_models import WorkItemStart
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

pytestmark = [pytest.mark.req("REQ-21"), pytest.mark.req("REQ-22")]


async def test_an_outcome_or_a_node_the_workflow_does_not_define_moves_nothing(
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

        spec, manifest = f"docs/spec/{item}/spec.md", f"docs/spec/{item}/manifest.yaml"
        await signal_result(
            handle, result("write-spec", "skip-ahead", paths_found=(spec, manifest))
        )
        refused = await until(handle, lambda p: p.last_refusal is not None)
        assert refused.node == "write-spec" and refused.trail == ("write-spec",)
        assert "no outcome skip-ahead" in (refused.last_refusal or "")

        await signal_result(handle, result("spec", paths_found=(spec, manifest)))
        wrong_node = await until(
            handle, lambda p: "arrived while the item is at write-spec" in (p.last_refusal or "")
        )
        assert wrong_node.node == "write-spec"
        await handle.cancel()

    async with postgres.get_session() as session:
        assert await WorkItemRepository().artifacts(session, item) == []


async def test_a_step_is_never_given_to_an_agent_the_ledger_does_not_show_hired(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    board_user: BoardUser,
    journey_stack: StackAddresses,
) -> None:
    services = Services(postgres)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )

    async with running_worker(runner, journey_stack) as (client, queue):
        item, handle = await start_item(client, queue, programme, "meta-pm")
        with pytest.raises(WorkflowFailureError):
            await handle.result()

    async with postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    refusals = [
        DecisionRecord.model_validate(e.payload)
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION and e.payload.get("role") == "step-assignment"
    ]
    assert [(r.target_version, r.choice) for r in refusals] == [
        (f"{item}:write-outline:1", "refuse")
    ]
    assert "no agent is hired as product-manager" in refusals[0].reasons[0]


async def test_an_item_that_started_on_another_contract_is_refused(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    item = uuid4()
    async with postgres.transaction() as session:
        await WorkItemRepository().start(
            session,
            WorkItemStart(work_item_id=item, contract_tag="v3.0.0-rc.1", contract_commit="a" * 40),
        )

    with pytest.raises(StepRefusedError, match="started on v3.0.0-rc.1 at a{40}"):
        await runner.open_step(programme, item, "write-spec", 1)
    with pytest.raises(StepRefusedError, match="started on"):
        await runner.start_work_item(programme, item, "development")
