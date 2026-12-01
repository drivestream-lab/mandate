"""Shared pieces of the step engine journeys: role cards in the meta repo, hiring, a worker and
a way to watch a work item."""

import asyncio
import base64
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
import yaml
from temporalio.client import Client, WorkflowExecutionStatus, WorkflowHandle
from temporalio.contrib.pydantic import pydantic_data_converter

from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.business_services.roles.role_service import HIRE_OPTION
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.business_services.runner.step_runner_service import StepRunnerService, StepWiring
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.di.dependency_container import configure_container, get_container, reset_container
from src.engine.workflows.step_workflow import StepWorkflow
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.assignment_watch_models import StallPolicy
from src.models.programme_models import Programme
from src.models.role_models import RoleCard
from src.models.step_models import (
    StepProgress,
    StepResultInput,
    StepWorkflowInput,
    StepWorkflowResult,
)
from src.worker_main import build_worker
from tests.journeys.hire_a_role.support import (
    candidate_agent,
    card_for,
    contract_roles,
    hire,
    proposal_for,
    role_service,
)
from tests.journeys.journey_support import AppCredentials, RunNamespace, StackAddresses
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

OWNER = "drivestream-lab"
META_REPO = "mandate-sandbox-meta"
SKILLS_BY_ROLE: dict[str, tuple[str, ...]] = {
    "product-manager": ("write-outline", "write-prd"),
    "principal-engineer": ("run-readiness",),
    "tech-lead": ("write-spec", "review-spec"),
    "software-engineer": ("build-wave", "close-wave"),
    "code-reviewer": ("review-code",),
    "quality-engineer": ("write-tests",),
    "platform-engineer": ("provision-environment",),
    "intent-decider": ("sign-gate",),
    "design-decider": ("sign-gate",),
    "release-decider": ("sign-gate",),
    "housekeeping-decider": ("sign-gate",),
}
"""The role cards the programme keeps: which skills each contract role holds."""
WAIT_SECONDS = 120


def role_cards() -> dict[str, RoleCard]:
    return {
        role: card_for(role).model_copy(update={"skills": skills})
        for role, skills in SKILLS_BY_ROLE.items()
    }


def commit_role_cards(
    credentials: AppCredentials, namespace: RunNamespace, programme_config: bytes
) -> str:
    """Commit the programme configuration and every role card to a run branch of the meta repo,
    and return the commit that holds them all."""
    token = credentials.installation_token(("mandate-sandbox-svc", META_REPO))
    own = programme_config.replace(
        b"programme_slug: mandate-sandbox", b"programme_slug: step-engine"
    )
    assert own != programme_config
    files = {"config/programme.yaml": own}
    for role, card in role_cards().items():
        files[f"config/roles/{role}.yaml"] = yaml.safe_dump(card.model_dump(mode="json")).encode()
    with httpx.Client(
        base_url=f"https://api.github.com/repos/{OWNER}/{META_REPO}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    ) as client:
        base = client.get("/git/ref/heads/develop").raise_for_status().json()["object"]["sha"]
        branch = namespace.branch("role-cards")
        client.post(
            "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base}
        ).raise_for_status()
        commit = base
        for path, content in files.items():
            body: dict[str, str] = {
                "message": f"{namespace.prefix} {path}",
                "content": base64.b64encode(content).decode(),
                "branch": branch,
            }
            current = client.get(f"/contents/{path}", params={"ref": branch})
            if current.status_code == 200:
                body["sha"] = current.json()["sha"]
            commit = str(
                client.put(f"/contents/{path}", json=body)
                .raise_for_status()
                .json()["commit"]["sha"]
            )
        return commit


async def hire_into(
    services: Services,
    programme: Programme,
    role: str,
    desk: AgentDesk,
    paperclip: PaperclipService,
    board_user: BoardUser,
    candidate: str = "",
) -> str:
    """Hire a real Paperclip agent into the role on the programme, decided by the board user."""
    agent = candidate_agent(desk, f"Step {role}{candidate}")
    chosen = await decide_hire(
        services, programme, role, agent, desk, paperclip, board_user, HIRE_OPTION
    )
    assert chosen == HIRE_OPTION
    return agent


async def decide_hire(
    services: Services,
    programme: Programme,
    role: str,
    agent: str,
    desk: AgentDesk,
    paperclip: PaperclipService,
    board_user: BoardUser,
    answer: str,
) -> str | None:
    """Put the agent to the board user for the role and record the answer (hire or decline)."""
    proposal = proposal_for(agent, role_cards()[role], programme=programme.config.programme_slug)
    return await hire(
        role_service(services),
        proposal,
        contract_roles(),
        desk,
        paperclip,
        board_user,
        answer,
    )


def step_runner(
    services: Services,
    postgres: PostgresService,
    paperclip: PaperclipService,
    access: GitHubRepositoryAccessService,
    holders: frozenset[str],
) -> StepRunnerService:
    return StepRunnerService(
        paperclip,
        postgres,
        WorkItemRepository(),
        ProgrammeReadinessService(paperclip, access),
        access,
        role_service(services),
        services.ledger,
        StepWiring(stamp=STAMP, holders=holders),
    )


def assignment_watch(
    services: Services, paperclip: PaperclipService, holders: frozenset[str], stall_after: timedelta
) -> AssignmentWatchService:
    return AssignmentWatchService(
        paperclip,
        services.ledger,
        role_service(services),
        StepWiring(stamp=STAMP, holders=holders),
        StallPolicy(after=stall_after),
    )


@asynccontextmanager
async def running_worker(
    runner: StepRunnerService, stack: StackAddresses
) -> AsyncGenerator[tuple[Client, str]]:
    """A Temporal worker whose activities use this runner, on a queue of its own."""
    reset_container()
    configure_container()
    get_container().binder.bind(StepRunnerService, to=runner)
    client = await Client.connect(stack.temporal_address, data_converter=pydantic_data_converter)
    queue = f"step-engine-{uuid4().hex[:10]}"
    try:
        async with build_worker(client, queue):
            yield client, queue
    finally:
        reset_container()


async def start_item(
    client: Client, queue: str, programme: Programme, entrypoint: str
) -> tuple[UUID, WorkflowHandle[StepWorkflow, StepWorkflowResult]]:
    item = uuid4()
    handle = await client.start_workflow(
        StepWorkflow.run,
        StepWorkflowInput(work_item_id=item, programme=programme, entrypoint=entrypoint),
        id=f"step-engine-{item}",
        task_queue=queue,
        execution_timeout=timedelta(seconds=600),
    )
    return item, handle


async def until(
    handle: WorkflowHandle[StepWorkflow, StepWorkflowResult],
    ready: Callable[[StepProgress], bool],
) -> StepProgress:
    """The work item's progress as soon as it satisfies the condition."""
    progress = StepProgress()
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            progress = await handle.query(StepWorkflow.progress)
        except Exception:
            if (await handle.describe()).status is WorkflowExecutionStatus.FAILED:
                await handle.result()
            progress = StepProgress()
        if ready(progress):
            return progress
        await asyncio.sleep(0.5)
    raise AssertionError(f"the work item did not reach the expected point in time: {progress}")


def result(
    node: str, issue_id: str | None, author: str, outcome: str = "pass", **facts: object
) -> StepResultInput:
    return StepResultInput.model_validate(
        {"node": node, "issue_id": issue_id, "outcome": outcome, "author": author, **facts}
    )


async def signal_result(
    handle: WorkflowHandle[StepWorkflow, StepWorkflowResult], step: StepResultInput
) -> None:
    await handle.signal(StepWorkflow.submit_result, step)
