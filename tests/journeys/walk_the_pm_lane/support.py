"""Starting an item, waiting for it, and reading what the walk left behind."""

import asyncio
import time
from datetime import datetime
from uuid import UUID, uuid4

import httpx
from sqlalchemy import text

from src.engine.workflows.lane_workflow import LaneInput
from src.models.lane_models import LaneState, LaneStatusType, NewWorkItemRequest
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.walk_the_pm_lane.conftest import Lane

BRIEF = "Let customers pay with a saved card link"


async def start(lane: Lane, brief: str = BRIEF) -> str:
    item = str(uuid4())
    await lane.client.start_workflow(
        "LaneWorkflow",
        LaneInput(
            work_item_id=item,
            programme=lane.slug,
            meta_repo=META_REPO,
            request=NewWorkItemRequest(programme=lane.slug, kind="initiative", brief=brief),
        ),
        id=f"lane-{item}",
        task_queue=lane.queue,
    )
    return item


async def stored(lane: Lane, item: str) -> LaneState | None:
    async with lane.postgres.get_session() as session:
        record = await lane.items.lane(session, UUID(item))
    if record is None:
        return None
    if record.state.initiative_id not in lane.started:
        lane.started.append(record.state.initiative_id)
        lane.branches.append(record.state.branch)
    return record.state


async def until(lane: Lane, item: str, done: set[LaneStatusType], seconds: int = 600) -> LaneState:
    """Wait until the item's stored state is one of `done`; fail with its history otherwise."""
    deadline = time.monotonic() + seconds
    state: LaneState | None = None
    handle = lane.client.get_workflow_handle(f"lane-{item}")
    while time.monotonic() < deadline:
        state = await stored(lane, item)
        if state is not None and state.status in done:
            return state
        description = await handle.describe()
        if description.status is not None and description.status.name == "FAILED":
            await handle.result()  # raises with the workflow's own failure
        await asyncio.sleep(2)
    raise AssertionError(
        f"not done: {None if state is None else (state.node, state.status, state.history)}"
    )


def github_get(token: str, path: str) -> httpx.Response:
    with httpx.Client(
        base_url="https://api.github.com",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    ) as client:
        return client.get(path)


async def assert_nothing_twice(lane: Lane, item: str, state: LaneState, token: str) -> None:
    """No step issue, forge commit or pull request was made twice for this item."""
    issues = [
        i
        for i in await lane.paperclip.list_issues()
        if f"Work item: {item}\n" in (i.description or "")
    ]
    steps = [
        line.split(" (role ")[0]
        for i in issues
        for line in (i.description or "").splitlines()
        if line.startswith("Step: ")
    ]
    assert len(steps) == len(set(steps)), steps
    base = "/repos/drivestream-lab/" + META_REPO
    pulls = github_get(token, f"{base}/pulls?state=all&head=drivestream-lab:{state.branch}").json()
    # Each journey test has its own database, so an earlier test of the run may have minted the
    # same initiative id and used the same branch: only pull requests opened after this item was
    # stored are this item's.
    async with lane.postgres.get_session() as session:
        row = await session.execute(
            text("SELECT created_at FROM runner.work_items WHERE work_item_id = :id"),
            {"id": UUID(item)},
        )
        started: datetime = row.scalar_one()
    mine = [
        p["number"]
        for p in pulls
        if datetime.fromisoformat(str(p["created_at"]).replace("Z", "+00:00")) >= started
    ]
    assert mine == [state.pr_number], (mine, [p["number"] for p in pulls])
    commits = github_get(token, f"{base}/compare/develop...{state.branch}").json()["commits"]
    trailers = [
        (line.split(": ", 1)[1] if ": " in line else line)
        for c in commits
        for line in c["commit"]["message"].splitlines()
        if line.startswith(("Mandate-Node: ", "Mandate-Visit: "))
    ]
    pairs = list(zip(trailers[0::2], trailers[1::2], strict=True))
    assert len(pairs) == len(set(pairs)), pairs
