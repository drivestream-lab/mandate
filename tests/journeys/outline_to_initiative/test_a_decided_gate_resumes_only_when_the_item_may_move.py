"""Journey: a decided gate moves its work item only when it may. A stopped item, an item that
started on another contract, a gate outcome the workflow does not define and a programme that is
not ready all move nothing and say why; a resume that failed is tried again by the next settle; a
resume into a node visited before opens a new visit.

Real Temporal, Paperclip, Postgres and the sandbox meta repo; the contract is the pinned release.
"""

from uuid import uuid4

import pytest

from src.business_services.programmes.programme_readiness_service import (
    ProgrammeNotReadyError,
    ProgrammeReadinessService,
)
from src.business_services.runner.gate_resume_service import (
    PASS_OUTCOME,
    GateResumeService,
    resume_run_name,
)
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.intake.outline_rules import outline_gate
from src.engine.workflows.step_rules import StepRefusedError
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.infra_services.temporal_step_starter_service import TemporalStepStarterService
from src.models.intake_models import OutlineOutcomeType
from src.models.programme_models import Programme
from src.models.signoff_models import MANDATE_ACTOR
from src.models.step_models import GateResumeStateType, StopRequest
from src.models.work_item_models import WorkItemStart
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.journey_support import StackAddresses
from tests.journeys.outline_to_initiative.intake_support import (
    answer,
    intake_service,
    outline,
    submission,
)
from tests.journeys.outline_to_initiative.support import (
    hire_into,
    result,
    running_worker,
    signal_result,
    step_runner,
    until,
)
from tests.journeys.outline_to_initiative.test_an_accepted_outline_starts_the_next_step import (
    _handle,  # pyright: ignore[reportPrivateUsage]
)
from tests.journeys.outline_to_initiative.test_opening_a_step_refuses_when_mandates_permissions_drift import (  # noqa: E501
    _set_assigning,  # pyright: ignore[reportPrivateUsage]
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import ScriptedRole, Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = [pytest.mark.req("REQ-21")]

GATE = "outline"


async def _moves_nothing(services: Services, item: object, decision: str) -> str:
    records = await services.ledger.decision_records(
        MANDATE_ACTOR, "step-assignment", f"{item}:{GATE}:{decision}:resume"
    )
    assert len(records) == 1 and records[0].choice == "refuse"
    return records[0].reasons[0]


async def test_a_stopped_item_a_moved_pin_and_an_undefined_outcome_move_nothing(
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
    running, stopped, moved = uuid4(), uuid4(), uuid4()
    await runner.start_work_item(programme, running, "meta-pm")
    await runner.start_work_item(programme, stopped, "meta-pm")
    await runner.stop_for(programme, stopped, StopRequest(reason="lead stop", stopped_by="lead"))
    async with postgres.transaction() as session:
        await WorkItemRepository().start(
            session,
            WorkItemStart(work_item_id=moved, contract_tag="v3.0.0-rc.1", contract_commit="a" * 40),
        )

    assert await runner.node_after_gate(programme, running, GATE, PASS_OUTCOME, "d1") == "write-prd"
    assert await runner.node_after_gate(programme, running, GATE, "declined", "d2") is None
    assert "no outcome declined" in await _moves_nothing(services, running, "d2")
    assert await runner.node_after_gate(programme, running, "write-prd", PASS_OUTCOME, "d3") is None
    assert await runner.node_after_gate(programme, stopped, GATE, PASS_OUTCOME, "d4") is None
    assert "is stopped: lead stop" in await _moves_nothing(services, stopped, "d4")
    assert await runner.node_after_gate(programme, moved, GATE, PASS_OUTCOME, "d5") is None
    assert "started on v3.0.0-rc.1 at a" in await _moves_nothing(services, moved, "d5")

    for item in (stopped, moved):
        with pytest.raises(StepRefusedError):
            await runner.resume_work_item(programme, item, "write-prd")


async def test_a_programme_that_is_not_ready_refuses_the_resume_and_records_it(
    postgres: PostgresService,
    paperclip: PaperclipService,
    mandate_identity: MandateIdentity,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    item = uuid4()
    await runner.start_work_item(programme, item, "meta-pm")
    _set_assigning(mandate_identity, mandate_identity.agent_id, False)
    try:
        with pytest.raises(ProgrammeNotReadyError, match="may not assign tasks to agents"):
            await runner.resume_work_item(programme, item, "write-prd")
    finally:
        _set_assigning(mandate_identity, mandate_identity.agent_id, True)
    refused = await services.ledger.decision_records(
        MANDATE_ACTOR, "step-assignment", f"{item}:resume:write-prd"
    )
    assert [r.choice for r in refused] == ["refuse"]


async def test_a_resume_into_a_node_visited_before_opens_a_new_visit(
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
    engineer = await hire_into(
        services, programme, "principal-engineer", desk, paperclip, board_user
    )
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    item = uuid4()
    await runner.start_work_item(programme, item, "meta-pm")
    first = await runner.open_step(programme, item, "write-prd", 1)
    first_review = await runner.open_step(programme, item, "run-readiness", 1)
    async with running_worker(runner, journey_stack) as (client, queue):
        resume = GateResumeService(
            runner, TemporalStepStarterService(journey_stack.temporal_address, queue)
        )
        resumed = await resume.resume(programme, item, GATE, PASS_OUTCOME, "again")
        assert resumed.state is GateResumeStateType.RESUMED
        progress = await until(
            _handle(client, resume_run_name(item, GATE, "again")),
            lambda p: p.node == "write-prd" and p.issue_id is not None,
        )
        assert progress.visit == 2 and progress.issue_id not in (None, first.issue_id)
        assert progress.issue_id is not None
        assert (await paperclip.get_issue(progress.issue_id)).assignee_agent_id == manager

        # The next node the resumed run reaches was visited before too: it opens visit 2 as well,
        # a new issue for the principal engineer, never the earlier one.
        handle = _handle(client, resume_run_name(item, GATE, "again"))
        await signal_result(
            handle,
            result("write-prd", progress.issue_id, manager, paths_found=(f"docs/prd/{item}.md",)),
        )
        review = await until(handle, lambda p: p.node == "run-readiness" and p.issue_id is not None)
    assert review.visit == 2 and review.issue_id not in (None, first_review.issue_id)
    assert review.issue_id is not None
    assert (await paperclip.get_issue(review.issue_id)).assignee_agent_id == engineer


async def test_a_resume_that_failed_leaves_the_decision_and_the_next_settle_retries(
    postgres: PostgresService,
    paperclip: PaperclipService,
    mandate_identity: MandateIdentity,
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
        plain = intake_service(services, postgres, paperclip, repository_access, board_user)
        text = outline("Reading list")
        asked = await plain.submit(programme, submission(text), ScriptedRole(desk))
        answer(board_user, asked, text, "accept")
        accepted = await plain.settle(programme, submission(text))
        assert accepted.outcome is OutlineOutcomeType.ACCEPTED and accepted.gate_id is not None
        assert accepted.work_item_id is not None
        item = accepted.work_item_id
        resuming = intake_service(
            services,
            postgres,
            paperclip,
            repository_access,
            board_user,
            resume=GateResumeService(runner, starter),
        )
        gate = outline_gate(
            (
                await ProgrammeReadinessService(paperclip, repository_access).pinned_contract(
                    programme
                )
            ).workflow
        )
        run = resume_run_name(item, gate, str(accepted.gate_id))

        # The run starts but is refused (Mandate may not assign): it fails and leaves no resume.
        _set_assigning(mandate_identity, mandate_identity.agent_id, False)
        try:
            first = await resuming.settle(programme, submission(text))
            assert first.outcome is OutlineOutcomeType.ACCEPTED
            assert first.resume is not None and first.resume.state is GateResumeStateType.RESUMED
            with pytest.raises(Exception, match="(?i)workflow execution failed"):
                await _handle(client, run).result()
        finally:
            _set_assigning(mandate_identity, mandate_identity.agent_id, True)
        assert not await runner.was_resumed(run)

        # The next settle sends the same decision again and the failed run is replaced.
        again = await resuming.settle(programme, submission(text))
        assert again.resume is not None and again.resume.state is GateResumeStateType.RESUMED
        progress = await until(
            _handle(client, run), lambda p: p.node == "write-prd" and p.issue_id is not None
        )
        assert progress.issue_id is not None
        assert (await paperclip.get_issue(progress.issue_id)).assignee_agent_id == manager
        assert await runner.was_resumed(run)

        # Now it has resumed once: seeing the decision again starts nothing.
        third = await resuming.settle(programme, submission(text))
        assert third.resume is not None
        assert third.resume.state is GateResumeStateType.ALREADY_RESUMED


async def test_an_unreachable_temporal_never_hides_the_accepted_decision(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
) -> None:
    services = Services(postgres)
    await hire_into(services, programme, "product-manager", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    intake = intake_service(
        services,
        postgres,
        paperclip,
        repository_access,
        board_user,
        resume=GateResumeService(runner, TemporalStepStarterService("localhost:1", "no-queue")),
    )
    text = outline("Tag cloud")
    asked = await intake.submit(programme, submission(text), ScriptedRole(desk))
    answer(board_user, asked, text, "accept")
    settled = await intake.settle(programme, submission(text))
    assert settled.outcome is OutlineOutcomeType.ACCEPTED and settled.work_item_id is not None
    assert settled.resume is not None and settled.resume.state is GateResumeStateType.FAILED
    assert "could not be carried on" in (settled.resume.reason or "")
