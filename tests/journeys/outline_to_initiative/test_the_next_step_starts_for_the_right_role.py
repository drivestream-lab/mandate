"""Journey: when a step finishes, the next step starts for the right role agent as a Paperclip
issue with no human action, and the item stops at a step that waits for a person.

Real Temporal, Paperclip, Postgres and the sandbox meta repo (which holds the role cards); the
contract is the pinned prayog-skills release. The agents are hired through the ledger first.
"""

from uuid import UUID

import pytest

from src.business_services.roles.role_service import HIRE_OPTION
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import DecisionRecord, LedgerEntryType
from src.models.programme_models import Programme
from src.models.step_models import StepRunStateType, StepWorkflowResult
from src.models.work_item_models import WorkItemStateType
from tests.journeys.journey_support import StackAddresses
from tests.journeys.outline_to_initiative.support import (
    result,
    running_worker,
    signal_result,
    start_item,
    step_runner,
    until,
    hire_into,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = [pytest.mark.req("REQ-21"), pytest.mark.req("REQ-22"), pytest.mark.req("REQ-25")]


def _spec_paths(item: UUID) -> tuple[str, str]:
    return f"docs/spec/{item}/spec.md", f"docs/spec/{item}/manifest.yaml"


async def test_each_step_starts_for_its_roles_agent_and_a_waiting_step_is_not_started(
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
    quality = await hire_into(services, programme, "quality-engineer", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )

    async with running_worker(runner, journey_stack) as (client, queue):
        item, handle = await start_item(client, queue, programme, "development")

        # The first step is an issue assigned to the tech lead's agent.
        first = await until(handle, lambda p: p.node == "write-spec" and p.issue_id is not None)
        assert first.issue_id is not None
        issue = await paperclip.get_issue(first.issue_id)
        assert issue.assignee_agent_id == tech_lead and str(item) in (issue.description or "")

        # A step that produced only one of its two artifacts, or one that fails its schema, is
        # missing: the item does not move.
        spec, manifest = _spec_paths(item)
        await signal_result(
            handle, result("write-spec", first.issue_id, tech_lead, paths_found=(spec,))
        )
        partial = await until(handle, lambda p: bool(p.missing))
        assert partial.node == "write-spec" and partial.missing == ("work-manifest",)
        await signal_result(
            handle,
            result(
                "write-spec",
                first.issue_id,
                tech_lead,
                paths_found=(spec, manifest),
                paths_failing_schema=(manifest,),
            ),
        )
        await until(handle, lambda p: p.missing == ("work-manifest",) and p.last_refusal is None)

        # Both artifacts present and valid: the next step starts by itself, for the quality engineer.
        await signal_result(
            handle, result("write-spec", first.issue_id, tech_lead, paths_found=(spec, manifest))
        )
        second = await until(handle, lambda p: p.node == "write-tests" and p.issue_id is not None)
        assert second.issue_id is not None and second.issue_id != first.issue_id
        assert (await paperclip.get_issue(second.issue_id)).assignee_agent_id == quality

        await signal_result(
            handle,
            result(
                "write-tests", second.issue_id, quality, paths_found=(f"tests/acceptance/{item}/",)
            ),
        )
        third = await until(handle, lambda p: p.node == "review-spec" and p.issue_id is not None)
        assert third.issue_id is not None
        assert (await paperclip.get_issue(third.issue_id)).assignee_agent_id == tech_lead

        # The next node is an external action: it waits for its owner and is never started.
        await signal_result(handle, result("review-spec", third.issue_id, tech_lead))
        ended: StepWorkflowResult = await handle.result()

    assert ended.state is StepRunStateType.AWAITING_HOLDER
    assert (ended.node, ended.holder) == ("spec-pr-action", "engineering")
    assert ended.trail == ("write-spec", "write-tests", "review-spec", "spec-pr-action")

    # What the steps produced is attached with its author and the contract version; the
    # schema failure is kept as such and the item is pinned to the tag and its commit.
    async with postgres.get_session() as session:
        stored = await WorkItemRepository().artifacts(session, item)
        record = await WorkItemRepository().get(session, item)
    assert record is not None and record.state is WorkItemStateType.RUNNING
    assert record.contract_tag == "v3.0.0-rc.1" and len(record.contract_commit) == 40
    assert {(a.artifact_name, a.schema_valid) for a in stored} == {
        ("spec", True),
        ("work-manifest", False),
        ("work-manifest", True),
        ("tests", True),
    }
    assert {a.author for a in stored} == {tech_lead, quality}
    assert {a.contract_version for a in stored} == {"v3.0.0-rc.1"}

    # Each assignment is in the ledger, with the agent it went to.
    async with postgres.get_session() as session:
        entries = await services.repository.read_all(session)
    assigned = {
        DecisionRecord.model_validate(e.payload).target_version: DecisionRecord.model_validate(
            e.payload
        )
        for e in entries
        if e.entry_type == LedgerEntryType.DECISION and e.payload.get("role") == "step-assignment"
    }
    assert set(assigned) == {
        f"{item}:write-spec:1",
        f"{item}:write-tests:1",
        f"{item}:review-spec:1",
    }
    assert assigned[f"{item}:write-tests:1"].choice == f"assign:{quality}"
    assert [e.reference for e in assigned[f"{item}:write-tests:1"].evidence][1] == quality
    assert HIRE_OPTION == "hire"
