"""Journey: every work item has exactly one GitHub issue in the meta repo, found by a hidden marker.

Real Postgres (the ledger and the work items), real Paperclip, and the sandbox meta repo as
Mandate's App. The issue is a one-way copy: a retry makes no second issue, a state change updates
it, and an edit made in GitHub changes nothing in Mandate and is overwritten by the next sync.
"""

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
from pydantic import JsonValue, TypeAdapter

from src.business_services.github.issue_copy_service import IssueCopyService
from src.business_services.programmes.programme_readiness_service import (
    ProgrammeReadinessService,
)
from src.configs.github_app_settings import GitHubAppSettings
from src.database.postgres.repository.runner.work_item_repository import WorkItemRepository
from src.engine.issue_copies.issue_copy_rules import IssueCopyRefusedError
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.github_repository_access_service import GitHubRepositoryAccessService
from src.infra_services.paperclip_service import PaperclipService
from src.infra_services.postgres_service import PostgresService
from src.models.contract_models import PinnedContract
from src.models.issue_copy_models import IssueCopyItem, IssueStateType
from src.models.programme_models import Programme
from src.models.work_item_models import WorkItemStateType
from tests.journeys.journey_support import AppCredentials
from tests.journeys.outline_to_initiative.support import META_REPO, OWNER, hire_into, step_runner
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


async def test_a_work_item_has_one_issue_that_follows_it_one_way(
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
    await hire_into(services, programme, "tech-lead", desk, paperclip, board_user)
    runner = step_runner(
        services, postgres, paperclip, repository_access, frozenset({board_user.user_id})
    )
    pinned: PinnedContract = await ProgrammeReadinessService(
        paperclip, repository_access
    ).pinned_contract(programme)
    copies = IssueCopyService(github, services.ledger, STAMP)
    work_item = uuid4()
    item = IssueCopyItem(
        initiative=f"INIT-JOURNEY-{uuid4().hex[:8]}",
        item_id=f"TASK-{work_item.hex[:8]}",
        title=f"Work item {work_item.hex[:8]}",
        kind=pinned.contract.kinds[0],
        attributes=(pinned.contract.attributes[0],),
        state=IssueStateType.PLANNED,
    )
    wanted_attribute = (
        f"{pinned.contract.derived_labels.attr_prefix}{pinned.contract.attributes[0]}"
    )
    wanted_kind = f"{pinned.contract.derived_labels.kind_prefix}{pinned.contract.kinds[0]}"
    # An unrelated issue with the very same title: a copy is never matched by title.
    lookalike = (
        person.post("/issues", json={"title": item.title, "body": "not a copy"})
        .raise_for_status()
        .json()["number"]
    )
    try:
        await runner.start_work_item(programme, work_item, "development")
        first = await copies.sync(META_REPO, pinned, item)
        assert first.created and first.number != lookalike
        assert len(_copies_of(person, item.key)) == 1
        assert _labels(_issue(person, first.number)) == {wanted_kind, wanted_attribute}

        # A retry, and two retries at once, make no second issue.
        again = await copies.sync(META_REPO, pinned, item)
        assert (again.number, again.created, again.updated) == (first.number, False, False)
        fresh = IssueCopyService(github, services.ledger, STAMP)
        raced = await asyncio.gather(
            copies.sync(META_REPO, pinned, item), fresh.sync(META_REPO, pinned, item)
        )
        assert {r.number for r in raced} == {first.number}
        assert len(_copies_of(person, item.key)) == 1

        # The item moves; the issue follows, and only with labels the contract derives.
        gate = pinned.contract.derived_labels.gates[0]
        moved = item.model_copy(update={"state": IssueStateType.IN_REVIEW, "gate": gate})
        updated = await copies.sync(META_REPO, pinned, moved)
        assert (updated.number, updated.updated) == (first.number, True)
        issue = _issue(person, first.number)
        assert "State: in-review" in str(issue["body"])
        assert _labels(issue) == {wanted_kind, wanted_attribute, gate}
        with pytest.raises(IssueCopyRefusedError):
            await copies.sync(
                META_REPO, pinned, moved.model_copy(update={"kind": "not-a-kind-of-the-contract"})
            )

        # An edit in GitHub changes nothing in Mandate and is overwritten by the next sync,
        # even one that also removes the marker.
        entries_before = await services.entry_types()
        person.patch(
            f"/issues/{first.number}",
            json={"title": "renamed by a person", "body": "no marker", "state": "closed"},
        ).raise_for_status()
        async with postgres.get_session() as session:
            record = await WorkItemRepository().get(session, work_item)
        assert record is not None and record.state is WorkItemStateType.RUNNING
        assert await services.entry_types() == entries_before
        restored = await copies.sync(META_REPO, pinned, moved)
        assert (restored.number, restored.created, restored.updated) == (first.number, False, True)
        issue = _issue(person, first.number)
        assert issue["title"] == item.title and issue["state"] == "open"
        assert len(_copies_of(person, item.key)) == 1

        # Done closes the copy.
        await copies.sync(
            META_REPO, pinned, moved.model_copy(update={"state": IssueStateType.DONE})
        )
        assert _issue(person, first.number)["state"] == "closed"
    finally:
        for found in [
            lookalike,
            *(int(str(i["number"])) for i in _listed_copies(person, item.key)),
        ]:
            person.patch(
                f"/issues/{found}", json={"state": "closed", "state_reason": "not_planned"}
            )
        person.close()
