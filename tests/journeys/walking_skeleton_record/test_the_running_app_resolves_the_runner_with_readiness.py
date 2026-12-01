"""Journey: the container the deployed worker builds resolves the gate runner with the readiness
service wired (so a real initiative's PRD gate is asked for finished readiness), and says what
else the worker's services are wired with.

Real Postgres (a throwaway database the container's settings point at). Mandate's settings are
read from the environment exactly as the worker reads them; nothing is called on GitHub or
Paperclip, the services are only built.
"""

from pathlib import Path

import pytest

from src.business_services.gates.gate_decision_check_service import GateDecisionCheckService
from src.business_services.gates.reviewers_service import ReviewersService
from src.business_services.readiness.readiness_service import ReadinessService
from src.business_services.roles.role_service import RoleService
from src.business_services.runner.assignment_watch_service import AssignmentWatchService
from src.business_services.runner.step_runner_service import StepRunnerService
from src.business_services.runner.walking_skeleton_runner_service import (
    WalkingSkeletonRunnerService,
)
from src.configs.base_settings import BaseSettings
from src.di.dependency_container import provide_service, reset_container
from tests.journeys.journey_support import AppCredentials


@pytest.mark.req("REQ-27")
def test_the_worker_container_resolves_the_runner_with_readiness_wired(
    database: str,
    test_app_credentials: AppCredentials,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    folder = test_app_credentials.private_key_path.parent
    token = tmp_path / "agent-token"
    token.write_text("not-a-real-token")
    monkeypatch.setenv("GITHUB_APP_APP_ID_FILE", str(folder / "github-app-id"))
    monkeypatch.setenv(
        "GITHUB_APP_INSTALLATION_ID_FILE", str(folder / "github-app-installation-id")
    )
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY_FILE", str(test_app_credentials.private_key_path))
    monkeypatch.setenv("PAPERCLIP_BASE_URL", "http://paperclip.invalid:3100")
    monkeypatch.setenv("PAPERCLIP_COMPANY_ID", "company")
    monkeypatch.setenv("PAPERCLIP_AGENT_ID", "agent")
    monkeypatch.setenv("PAPERCLIP_TOKEN_FILE", str(token))
    BaseSettings.clear_instances()
    reset_container()
    try:
        runner = provide_service(WalkingSkeletonRunnerService)
        assert isinstance(getattr(runner, "_readiness", None), ReadinessService)
        # What else the worker is built with.
        assert isinstance(provide_service(StepRunnerService), StepRunnerService)
        assert isinstance(provide_service(AssignmentWatchService), AssignmentWatchService)
        assert isinstance(provide_service(ReadinessService), ReadinessService)
        assert isinstance(provide_service(RoleService), RoleService)
        check = provide_service(GateDecisionCheckService)
        assert isinstance(getattr(check, "_reviewers", None), ReviewersService)
    finally:
        reset_container()
        BaseSettings.clear_instances()
