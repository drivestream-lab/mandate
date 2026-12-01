"""Journey: the real app and the real worker start against the throwaway stack and report wired;
a deployment missing a binding's settings refuses to start and exits non-zero.

Both processes are the production entry points (uvicorn on `src.main:get_application`, and
`python -m src.worker_main`), run as child processes with their settings in the environment.
"""

import os
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter

from src.worker_main import ASSIGNMENT_WATCH_SCHEDULE_ID
from tests.contract.paperclip.paperclip_stack import MandateIdentity
from tests.journeys.journey_support import AppCredentials, StackAddresses

pytestmark = [pytest.mark.req("REQ-21"), pytest.mark.req("REQ-63")]

_ROOT = Path(__file__).resolve().parents[3]
START_SECONDS = 90


def _environment(
    identity: MandateIdentity,
    credentials: AppCredentials,
    stack: StackAddresses,
    without: tuple[str, ...] = (),
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    folder = credentials.private_key_path.parent
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GH_TOKEN")}
    env.update(
        {
            "PAPERCLIP_BASE_URL": identity.base_url,
            "PAPERCLIP_COMPANY_ID": identity.company_id,
            "PAPERCLIP_AGENT_ID": identity.agent_id,
            "PAPERCLIP_TOKEN_FILE": str(identity.token_file),
            "GITHUB_APP_APP_ID_FILE": str(folder / "github-app-id"),
            "GITHUB_APP_INSTALLATION_ID_FILE": str(folder / "github-app-installation-id"),
            "GITHUB_APP_PRIVATE_KEY_FILE": str(credentials.private_key_path),
            "RUNNER_TEMPORAL_ADDRESS": stack.temporal_address,
            "RUNNER_POLL_ISSUE_IDS": '["wired-journey-issue"]',
            "RUNNER_TASK_QUEUE": f"wired-{uuid.uuid4().hex[:8]}",
            "JWT_ALGORITHM": "HS256",
            "JWT_SECRET_KEY": uuid.uuid4().hex,
            "APP_LOG_LEVEL": "INFO",
        }
    )
    for name in without:
        env.pop(name)
    return env | (extra or {})


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@contextmanager
def _process(
    command: list[str], env: dict[str, str], log: Path
) -> Generator[subprocess.Popen[bytes]]:
    with log.open("wb") as sink:
        child = subprocess.Popen(command, cwd=_ROOT, env=env, stdout=sink, stderr=subprocess.STDOUT)
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def _app_command(port: int) -> list[str]:
    return [
        sys.executable, "-m", "uvicorn", "src.main:get_application", "--factory",
        "--host", "127.0.0.1", "--port", str(port),
    ]  # fmt: skip


def _wiring_status(port: int, child: subprocess.Popen[bytes]) -> dict[str, object] | None:
    """The detailed health's wiring entry once the app answers, None if it exits first."""
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline and child.poll() is None:
        try:
            reply = httpx.get(f"http://127.0.0.1:{port}/health?detailed=true", timeout=5)
            wiring: dict[str, object] = reply.json()["services"]["wiring"]
            return wiring
        except (httpx.HTTPError, KeyError, ValueError):
            time.sleep(1)
    return None


async def _schedule_exists(client: Client, schedule_id: str) -> bool:
    return schedule_id in [s.id async for s in await client.list_schedules()]


def test_the_app_starts_wired_and_health_reports_every_service_and_reviewers(
    database: str,
    mandate_identity: MandateIdentity,
    test_app_credentials: AppCredentials,
    journey_stack: StackAddresses,
    tmp_path: Path,
) -> None:
    env = _environment(mandate_identity, test_app_credentials, journey_stack)
    port = _free_port()

    with _process(_app_command(port), env, tmp_path / "app.log") as app:
        wiring = _wiring_status(port, app)

    assert wiring is not None, (tmp_path / "app.log").read_text()[-1500:]
    assert wiring["status"] == "up"
    details = wiring["details"]
    assert isinstance(details, dict)
    for service in (
        "RoleService",
        "ReviewersService",
        "ReviewersScopeService",
        "OutlineIntakeService",
        "ReadinessService",
        "GateResumeService",
        "IssueCopyService",
        "StepRunnerService",
    ):
        assert details[service] is True
    assert details["reviewers_held"] is True


async def test_the_worker_starts_wired_and_schedules_its_sweep(
    database: str,
    mandate_identity: MandateIdentity,
    test_app_credentials: AppCredentials,
    journey_stack: StackAddresses,
    tmp_path: Path,
) -> None:
    env = _environment(mandate_identity, test_app_credentials, journey_stack)
    client = await Client.connect(
        journey_stack.temporal_address, data_converter=pydantic_data_converter
    )
    started = False
    with _process([sys.executable, "-m", "src.worker_main"], env, tmp_path / "worker.log") as w:
        deadline = time.monotonic() + START_SECONDS
        while time.monotonic() < deadline and w.poll() is None and not started:
            started = await _schedule_exists(client, ASSIGNMENT_WATCH_SCHEDULE_ID)
            time.sleep(1)
        still_running = w.poll() is None
    if started:
        await client.get_schedule_handle(ASSIGNMENT_WATCH_SCHEDULE_ID).delete()

    assert started and still_running, (tmp_path / "worker.log").read_text()[-1500:]


async def test_a_deployment_missing_a_binding_refuses_to_start_app_and_worker(
    database: str,
    mandate_identity: MandateIdentity,
    test_app_credentials: AppCredentials,
    journey_stack: StackAddresses,
    tmp_path: Path,
) -> None:
    env = _environment(
        mandate_identity,
        test_app_credentials,
        journey_stack,
        without=("GITHUB_APP_PRIVATE_KEY_FILE",),
    )
    port = _free_port()
    with _process(_app_command(port), env, tmp_path / "app.log") as app:
        assert _wiring_status(port, app) is None
        app_code = app.wait(timeout=30)
    client = await Client.connect(
        journey_stack.temporal_address, data_converter=pydantic_data_converter
    )
    with _process([sys.executable, "-m", "src.worker_main"], env, tmp_path / "worker.log") as w:
        worker_code = w.wait(timeout=START_SECONDS)

    assert app_code != 0
    assert "refusing to start" in (tmp_path / "app.log").read_text()
    assert worker_code != 0
    assert "refuses to start" in (tmp_path / "worker.log").read_text()
    assert not await _schedule_exists(client, ASSIGNMENT_WATCH_SCHEDULE_ID)


def test_a_person_who_is_both_outline_lead_and_holder_stops_the_app(
    database: str,
    mandate_identity: MandateIdentity,
    test_app_credentials: AppCredentials,
    journey_stack: StackAddresses,
    tmp_path: Path,
) -> None:
    env = _environment(
        mandate_identity,
        test_app_credentials,
        journey_stack,
        extra={
            "RUNNER_OUTLINE_LEADS": '["same-person"]',
            "RUNNER_OUTLINE_HOLDERS": '["same-person"]',
        },
    )
    port = _free_port()
    with _process(_app_command(port), env, tmp_path / "app.log") as app:
        assert _wiring_status(port, app) is None
        code = app.wait(timeout=30)

    assert code != 0
    assert "same-person" in (tmp_path / "app.log").read_text()
