"""Journey: every work item has exactly one GitHub issue in the meta repo, found by a hidden marker.

Real Postgres (the ledger and the work items), real Paperclip, and the sandbox meta repo as
Mandate's App. The step engine mirrors each work item to an issue, one way: a retry makes no
second issue, a move updates it, and an edit made in GitHub changes nothing in Mandate and is
overwritten. The service's negative paths (a race on the first create, a pending record, more than
one marked issue, another owner's repository) are produced live too.
"""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import JsonValue, TypeAdapter

from src.business_services.github.issue_copy_service import (
    PENDING,
    IssueCopyService,
    issue_copy_decision,
)
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.configs.github_app_settings import GitHubAppSettings
from src.business_services.runner.step_runner_service import StepRunnerService, StepWiring
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.issue_copies.issue_copy_rules import (
    IssueCopyPendingError,
    IssueCopyRefusedError,
    wanted,
)
from src.infra_services.github_app_service import GitHubAppService, GitHubError
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.issue_copy_models import IssueCopyItem, IssueStateType, IssueWrite
from src.models.programme_models import Programme
from src.models.step_models import StopRequest
from src.models.work_item_models import WorkItemStateType
from tests.journeys.hire_a_role.support import role_service
from tests.journeys.journey_support import AppCredentials
from tests.journeys.outline_to_initiative.support import (
    META_REPO,
    OWNER,
    hire_into,
    result,
)
from tests.journeys.sign_a_gate.conftest import BoardUser
from tests.journeys.sign_a_gate.support import STAMP, Services
from tests.journeys.test_agents.conftest import AgentDesk

pytestmark = pytest.mark.req("REQ-68")

_API = f"https://api.github.com/repos/{OWNER}/{META_REPO}"


@asynccontextmanager
async def _github_as_the_test_app(credentials: AppCredentials) -> AsyncGenerator[GitHubAppService]:
    folder = credentials.private_key_path.parent
    github = GitHubAppService(
        GitHubAppSettings(
            app_id_file=folder / "github-app-id",
            installation_id_file=folder / "github-app-installation-id",
            private_key_file=credentials.private_key_path,
        )
    )
    await github.initialize()
    try:
        yield github
    finally:
        await github.close()


@pytest.fixture
async def github(test_app_credentials: AppCredentials) -> AsyncIterator[GitHubAppService]:
    async with _github_as_the_test_app(test_app_credentials) as service:
        yield service


@pytest.fixture
def person(test_app_credentials: AppCredentials) -> httpx.Client:
    """A plain GitHub client, for what a person does in the browser and for reading back."""
    token = test_app_credentials.installation_token((META_REPO,))
    return httpx.Client(
        base_url=_API,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    )


def _listed_copies(person: httpx.Client, key: str) -> list[dict[str, object]]:
    """Every issue (open or closed) whose body opens with this item's marker, among the newest
    300 (the copies of this run are the newest issues of the repository)."""
    found: list[dict[str, object]] = []
    page = 1
    while page <= 3:
        params: dict[str, str | int] = {
            "state": "all",
            "sort": "created",
            "direction": "desc",
            "per_page": 100,
            "page": page,
        }
        batch = person.get("/issues", params=params).raise_for_status().json()
        found += [
            i
            for i in batch
            if "pull_request" not in i
            and str(i.get("body") or "").startswith(f"<!-- mandate-issue-copy: {key} -->")
        ]
        page += 1
    return found


def _copies_of(person: httpx.Client, key: str, expected: int = 1) -> list[dict[str, object]]:
    """The copies GitHub lists, once the listing (which lags a few seconds behind writes) shows
    the expected number or 40 seconds have passed."""
    deadline = time.monotonic() + 40
    found = _listed_copies(person, key)
    while len(found) != expected and time.monotonic() < deadline:
        time.sleep(2)
        found = _listed_copies(person, key)
    return found


def _issue(person: httpx.Client, number: int) -> dict[str, object]:
    return dict(person.get(f"/issues/{number}").raise_for_status().json())


def _labels(issue: dict[str, object]) -> set[str]:
    labels = TypeAdapter(list[dict[str, JsonValue]]).validate_python(issue["labels"])
    return {str(label["name"]) for label in labels}


def _copy_service(
    github: GitHubAppService, services: Services, window: timedelta | None = None
) -> IssueCopyService:
    if window is None:
        return IssueCopyService(github, services.ledger, services.postgres, STAMP)
    return IssueCopyService(github, services.ledger, services.postgres, STAMP, window)


def _item(work_item: UUID, programme: Programme, state: IssueStateType) -> IssueCopyItem:
    return IssueCopyItem(
        initiative=programme.config.programme_slug,
        item_id=str(work_item),
        title=f"Work item {work_item}",
        state=state,
    )


def _close_all(person: httpx.Client, keys: list[str], extra: list[int]) -> None:
    numbers = set(extra)
    for key in keys:
        numbers |= {int(str(i["number"])) for i in _listed_copies(person, key)}
    for number in numbers:
        person.patch(f"/issues/{number}", json={"state": "closed", "state_reason": "not_planned"})
    person.close()


async def test_the_step_engine_gives_a_work_item_one_issue_that_follows_it_one_way(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    github: GitHubAppService,
    programme: Programme,
    desk: AgentDesk,
    board_user: BoardUser,
    person: httpx.Client,
) -> None:
    services = Services(postgres)
    tech_lead = await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    runner = StepRunnerService(
        paperclip,
        postgres,
        WorkItemRepository(),
        ProgrammeReadinessService(paperclip, repository_access),
        repository_access,
        role_service(services),
        services.ledger,
        StepWiring(stamp=STAMP, holders=frozenset({board_user.user_id})),
        _copy_service(github, services),
    )
    work_item = uuid4()
    key = f"{programme.config.programme_slug}/{work_item}"
    lookalike = (
        person.post("/issues", json={"title": f"Work item {work_item}", "body": "not a copy"})
        .raise_for_status()
        .json()["number"]
    )
    try:
        started = await runner.start_work_item(programme, work_item, "development")
        (copy,) = _copies_of(person, key)
        number = int(str(copy["number"]))
        assert number != lookalike and "State: planned" in str(copy["body"])
        assert _labels(copy) == set() and copy["title"] == f"Work item {work_item}"

        # A retry of the start, and of the step, is one issue.
        await runner.start_work_item(programme, work_item, "development")
        first = await runner.open_step(programme, work_item, started.node, 1)
        await runner.open_step(programme, work_item, started.node, 1)
        assert len(_copies_of(person, key)) == 1
        assert "State: in-progress" in str(_issue(person, number)["body"])

        # The item moves; the issue follows without being told a state.
        paths = (f"docs/spec/{work_item}/spec.md", f"docs/spec/{work_item}/manifest.yaml")
        assert first.issue_id is not None
        moved = await runner.finish_step(
            programme,
            work_item,
            1,
            result("write-spec", first.issue_id, tech_lead, paths_found=paths),
        )
        assert moved.next_node == "write-tests"

        # An edit in GitHub changes nothing in Mandate and is put back by the next move.
        entries_before = await services.entry_types()
        person.patch(
            f"/issues/{number}",
            json={"title": "renamed by a person", "body": "no marker", "state": "closed"},
        ).raise_for_status()
        async with postgres.get_session() as session:
            record = await WorkItemRepository().get(session, work_item)
        assert record is not None and record.state is WorkItemStateType.RUNNING
        assert await services.entry_types() == entries_before
        await runner.open_step(programme, work_item, started.node, 1)
        issue = _issue(person, number)
        assert issue["title"] == f"Work item {work_item}" and issue["state"] == "open"
        assert str(issue["body"]).startswith(f"<!-- mandate-issue-copy: {key} -->")
        assert len(_copies_of(person, key)) == 1

        # The lead stops the item; the copy closes.
        assert await runner.stop_for(
            programme, work_item, StopRequest(reason="journey", stopped_by="lead")
        )
        stopped = _issue(person, number)
        assert stopped["state"] == "closed" and "State: stopped" in str(stopped["body"])
    finally:
        _close_all(person, [key], [lookalike])


async def test_two_processes_syncing_a_new_work_item_make_one_issue(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    github: GitHubAppService,
    programme: Programme,
    person: httpx.Client,
) -> None:
    services = Services(postgres)
    pinned = await ProgrammeReadinessService(paperclip, repository_access).pinned_contract(
        programme
    )
    item = _item(uuid4(), programme, IssueStateType.PLANNED)
    try:
        results = await asyncio.gather(
            *(_copy_service(github, services).sync(programme, pinned, item) for _ in range(4))
        )
        assert len({r.number for r in results}) == 1
        assert [r.created for r in results].count(True) == 1
        assert len(_copies_of(person, item.key)) == 1
    finally:
        _close_all(person, [item.key], [])


async def test_a_pending_create_is_waited_for_then_recovered_without_a_second_issue(
    postgres: PostgresService,
    paperclip: PaperclipService,
    repository_access: GitHubRepositoryAccessService,
    github: GitHubAppService,
    programme: Programme,
    person: httpx.Client,
) -> None:
    services = Services(postgres)
    pinned = await ProgrammeReadinessService(paperclip, repository_access).pinned_contract(
        programme
    )
    item = _item(uuid4(), programme, IssueStateType.IN_PROGRESS)
    repo = programme.config.meta_repo
    target = f"{repo}:{item.key}"
    made: list[int] = []
    try:
        # A crash after the create and before its number was kept: pending, and the issue exists.
        await services.ledger.record_decision_once(
            issue_copy_decision(target, repo, PENDING, datetime.now(UTC)), STAMP, "journey"
        )
        for _ in range(2):
            write = wanted(item, pinned.contract)
            made.append(
                (
                    person.post("/issues", json={"title": write.title, "body": write.body})
                    .raise_for_status()
                    .json()["number"]
                )
            )
        assert len(_copies_of(person, item.key, 2)) == 2

        # Too soon: nothing is created and the caller is told to retry.
        with pytest.raises(IssueCopyPendingError):
            await _copy_service(github, services).sync(programme, pinned, item)
        # Two marked issues: the sync stops and creates nothing.
        patient = _copy_service(github, services, timedelta(0))
        with pytest.raises(IssueCopyRefusedError, match="more than one"):
            await patient.sync(programme, pinned, item)
        assert len(_copies_of(person, item.key, 2)) == 2

        # One is no longer marked: the other is found, recorded and kept, no new issue.
        person.patch(f"/issues/{made[1]}", json={"body": "not a copy"}).raise_for_status()
        assert len(_copies_of(person, item.key, 1)) == 1
        found = await patient.sync(programme, pinned, item)
        assert (found.number, found.created) == (made[0], False)
        again = await _copy_service(github, services).sync(programme, pinned, item)
        assert (again.number, again.created) == (made[0], False)
        assert len(_copies_of(person, item.key)) == 1
    finally:
        _close_all(person, [item.key], made)


async def test_a_copy_is_only_written_in_the_programme_meta_repo(
    postgres: PostgresService,
    github: GitHubAppService,
) -> None:
    write = IssueWrite(title="t", body="b", labels=frozenset(), open=True)
    with pytest.raises(GitHubError):
        await github.create_issue("some-other-owner/some-repo", write)
    with pytest.raises(GitHubError):
        await github.update_issue("some-other-owner/some-repo", 1, write)
