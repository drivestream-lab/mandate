"""Journey: the work-items API over the real stack: POST, GET while starting, running and failed,
an unknown id, and resume on an item whose workflow has ended.

The routes are the product's, mounted on a FastAPI app with the product's error handler; the
Temporal client and the item query are the real ones on this run's Temporal and Postgres."""

import asyncio
import time
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.api.v1 import work_item_routes
from src.business_services.lane.work_item_query_service import WorkItemQueryService
from src.configs.runner_settings import RunnerSettings
from src.database.postgres.repository.fleet.fleet_repository import FleetRepository
from src.exceptions.app_exceptions import BaseAppException
from src.infra_services.temporal_lane_client_service import TemporalLaneClient
from src.models.fleet_models import OnboardingRecord, OnboardingStateType, ProgrammeRecord
from src.models.lane_models import NewWorkItemRequest
from tests.journeys.assignment_watch.support import META_REPO
from tests.journeys.journey_support import StackAddresses
from tests.journeys.walk_the_pm_lane.assembly import make_worker
from tests.journeys.walk_the_pm_lane.conftest import Lane

pytestmark = [pytest.mark.req("REQ-23"), pytest.mark.gate_app_only]

_BRIEF = {"kind": "initiative", "brief": "Let customers pay with a saved card link"}


def _app() -> FastAPI:
    app = FastAPI()

    async def handler(request: Request, exc: BaseAppException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code})

    app.exception_handler(BaseAppException)(handler)
    app.include_router(work_item_routes.router, prefix="/api/v1")
    return app


async def test_the_work_items_api_answers_starting_running_failed_and_unknown(
    lane: Lane, journey_stack: StackAddresses, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = RunnerSettings(
        temporal_address=journey_stack.temporal_address, task_queue=lane.queue
    )
    client = TemporalLaneClient(settings)
    query = WorkItemQueryService(lane.postgres, lane.items, FleetRepository())
    services: dict[type, object] = {TemporalLaneClient: client, WorkItemQueryService: query}

    def provide(cls: type) -> object:
        return services[cls]

    monkeypatch.setattr(work_item_routes, "provide_service", provide)
    if True:  # noqa: V201 (keeps the block indented as it was; no condition)
        app = _app()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://lane"
        ) as http:
            # A programme with no ready fleet is refused, whatever the kind. Which kind the lane
            # walks is the pin's to say, so the worker refuses another kind (below).
            refused = await http.post("/api/v1/work-items", json={"programme": lane.slug, **_BRIEF})
            assert refused.status_code == 409
            other = await http.post(
                "/api/v1/work-items", json={"programme": lane.slug, "kind": "bug", "brief": "x"}
            )
            assert other.status_code == 409
            fleet = FleetRepository()
            async with lane.postgres.transaction() as session:
                for name, repo in ((lane.slug, META_REPO), (f"{lane.slug}-gone", "no-such-repo")):
                    await fleet.save_programme(
                        session, ProgrammeRecord(programme=name, company_id="c", meta_repo=repo)
                    )
                    await fleet.add_onboarding(
                        session,
                        OnboardingRecord(
                            onboarding_id=uuid4(),
                            programme=name,
                            company_id="c",
                            meta_repo=repo,
                            input_digest=("0" if name == lane.slug else "1") * 64,
                            meta_commit="1" * 40,
                            registered_by="journey",
                            state=OnboardingStateType.READY,
                            updated_at=datetime.now(UTC),
                        ),
                    )

            # POST answers 202 and the item reads `starting` before anything stored it.
            created = await http.post("/api/v1/work-items", json={"programme": lane.slug, **_BRIEF})
            assert created.status_code == 202 and created.json()["status"] == "starting"
            item = created.json()["work_item_id"]
            assert (await http.get(f"/api/v1/work-items/{item}")).json()["status"] == "starting"

            # Once a worker takes the item up, GET reads its row: running, with its initiative.
            async with make_worker(lane.client, lane.queue, lane.service):
                deadline = time.monotonic() + 120
                seen: dict[str, object] = {}
                while time.monotonic() < deadline:
                    seen = (await http.get(f"/api/v1/work-items/{item}")).json()
                    if seen["status"] == "running":
                        break
                    await asyncio.sleep(1)
                assert seen["status"] == "running" and seen["initiative_id"]
                assert seen["node"] in {"write-outline", "outline", "write-prd"}

                # An item whose intake is refused ends its workflow failed: GET says failed with
                # the reason, and a resume on the ended workflow is a clear 409.
                bad = await http.post(
                    "/api/v1/work-items", json={"programme": f"{lane.slug}-gone", **_BRIEF}
                )
                bad_id = bad.json()["work_item_id"]
                reason = None
                gone: dict[str, object] = {}
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    gone = (await http.get(f"/api/v1/work-items/{bad_id}")).json()
                    if gone["status"] == "failed":
                        reason = gone["waiting_reason"]
                        break
                    await asyncio.sleep(1)
                assert reason, gone
                closed = await http.post(f"/api/v1/work-items/{bad_id}/resume")
                assert closed.status_code == 409

                # A kind the pin's lane does not walk ends failed, the reason naming the kind.
                bug = await http.post(
                    "/api/v1/work-items",
                    json={"programme": lane.slug, "kind": "bug", "brief": _BRIEF["brief"]},
                )
                bug_id = bug.json()["work_item_id"]
                why: object = None
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    seen_bug = (await http.get(f"/api/v1/work-items/{bug_id}")).json()
                    if seen_bug["status"] == "failed":
                        why = seen_bug["waiting_reason"]
                        break
                    await asyncio.sleep(1)
                assert isinstance(why, str) and "the kind bug is not the one" in why, why

                # An item the workflow gave up on is failed on its row, with the reason.
                stored = await lane.service.intake(
                    str(uuid4()),
                    lane.slug,
                    NewWorkItemRequest(programme=lane.slug, **_BRIEF),
                    META_REPO,
                )
                await lane.service.fail(stored.work_item_id, "an activity ran out of attempts")
                failed = (await http.get(f"/api/v1/work-items/{stored.work_item_id}")).json()
                assert failed["status"] == "failed"
                assert failed["waiting_reason"] == "an activity ran out of attempts"

            # An id nobody knows is a 404, for GET and for resume.
            nobody = uuid4()
            assert (await http.get(f"/api/v1/work-items/{nobody}")).status_code == 404
            assert (await http.post(f"/api/v1/work-items/{nobody}/resume")).status_code == 404
