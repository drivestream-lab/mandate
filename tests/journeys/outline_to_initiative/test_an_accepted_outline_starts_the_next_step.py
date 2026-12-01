"""Journey: when the outline gate is decided the work item carries on by itself. An accepted
outline starts the next skill step for the hired agent of its role with no human action; a
declined outline moves nothing and says so; the same decision seen again resumes once.

Real Temporal, Paperclip, Postgres and the sandbox meta repo; the contract is the pinned
prayog-skills release and the product manager agent is hired through the ledger first.
"""

import pytest
from temporalio.client import Client, WorkflowHandle

from src.business_services.intake.outline_intake_service import work_item_for
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.business_services.runner.gate_resume_service import (
    GateResumeService,
    PASS_OUTCOME,
    resume_run_name,
)
from src.business_services.runner.step_runner_service import ISSUE_EVIDENCE
from src.engine.intake.outline_rules import outline_gate
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.temporal_step_starter_service import TemporalStepStarterService
from src.models.contract_models import PinnedContract
from src.models.intake_models import OutlineOutcomeType
from src.models.programme_models import Programme
from src.models.step_models import GateResumeStateType, StepWorkflowResult
from src.engine.workflows.step_workflow import StepWorkflow
from tests.journeys.journey_support import StackAddresses
from tests.journeys.outline_to_initiative.intake_support import (
    answer,
    intake_service,
    outline,
    records,
    submission,
)
from tests.journeys.outline_to_initiative.support import (
    hire_into,
    running_worker,
    step_runner,
    until,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import Services
from tests.journeys.sign_a_gate.support import ScriptedRole
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = [pytest.mark.req("REQ-21")]


async def _pinned(
    paperclip: PaperclipService, access: GitHubRepositoryAccessService, programme: Programme
) -> PinnedContract:
    return await ProgrammeReadinessService(paperclip, access).pinned_contract(programme)


def _handle(client: Client, name: str) -> WorkflowHandle[StepWorkflow, StepWorkflowResult]:
    return client.get_workflow_handle(name, result_type=StepWorkflowResult)


async def test_an_accepted_outline_starts_the_next_step_for_the_hired_role_once(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
) -> None:
    services = Services(postgres)
    manager = await hire_into(services, programme, "product-manager", desk, paperclip, board_user)
    holders = frozenset({board_user.user_id})
    runner = step_runner(services, postgres, paperclip, repository_access, holders)
    async with running_worker(runner, journey_stack) as (client, queue):
        starter = TemporalStepStarterService(journey_stack.temporal_address, queue)
        resume = GateResumeService(runner, starter)
        intake = intake_service(
            services, postgres, paperclip, repository_access, board_user, resume=resume
        )
        text = outline("Saved searches")
        asked = await intake.submit(programme, submission(text), ScriptedRole(desk))
        answer(board_user, asked, text, "accept")
        accepted = await intake.settle(programme, submission(text))
        assert accepted.outcome is OutlineOutcomeType.ACCEPTED
        assert accepted.work_item_id is not None and accepted.gate_id is not None
        item = accepted.work_item_id

        # Nothing else was done by a person: write-prd is an issue for the product manager agent.
        gate = outline_gate((await _pinned(paperclip, repository_access, programme)).workflow)
        name = resume_run_name(item, gate, str(accepted.gate_id))
        progress = await until(
            _handle(client, name), lambda p: p.node == "write-prd" and p.issue_id is not None
        )
        assert progress.issue_id is not None
        issue = await paperclip.get_issue(progress.issue_id)
        assert issue.assignee_agent_id == manager and str(item) in (issue.description or "")

        # The same decision seen again resumes nothing a second time.
        await intake.settle(programme, submission(text))
        again = await resume.resume(programme, item, gate, PASS_OUTCOME, str(accepted.gate_id))
        assert again.state is GateResumeStateType.ALREADY_RESUMED and again.node == "write-prd"

    assigned = [
        r for r in await records(services, "step-assignment") if str(item) in r.target_version
    ]
    assert [r.target_version for r in assigned] == [f"{item}:write-prd:1"]
    assert [e.kind for e in assigned[0].evidence].count(ISSUE_EVIDENCE) == 1


async def test_a_declined_outline_moves_nothing_and_says_so(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    journey_stack: StackAddresses,
) -> None:
    services = Services(postgres)
    await hire_into(services, programme, "product-manager", desk, paperclip, board_user)
    holders = frozenset({board_user.user_id})
    runner = step_runner(services, postgres, paperclip, repository_access, holders)
    async with running_worker(runner, journey_stack) as (client, queue):
        resume = GateResumeService(
            runner, TemporalStepStarterService(journey_stack.temporal_address, queue)
        )
        intake = intake_service(
            services, postgres, paperclip, repository_access, board_user, resume=resume
        )
        text = outline("Weekly digest")
        asked = await intake.submit(programme, submission(text), ScriptedRole(desk))
        answer(board_user, asked, text, "decline")
        declined = await intake.settle(programme, submission(text))
        await intake.settle(programme, submission(text))
        assert declined.outcome is OutlineOutcomeType.DECLINED and asked.gate_id is not None
        gate = outline_gate((await _pinned(paperclip, repository_access, programme)).workflow)
        assert asked.initiative_id is not None
        item = work_item_for(programme.config.programme_slug, asked.initiative_id)
        with pytest.raises(Exception, match="(?i)not.?found|workflow"):
            await _handle(client, resume_run_name(item, gate, str(asked.gate_id))).describe()

    assert [
        r
        for r in await records(services, "step-assignment")
        if str(item) in r.target_version and ":write-prd:" in r.target_version
    ] == []
    moved_nothing = [
        r
        for r in await records(services, "step-assignment")
        if r.target_version.endswith(":resume")
    ]
    assert len(moved_nothing) == 1 and "moves nothing" in moved_nothing[0].reasons[0]
