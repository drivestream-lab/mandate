"""Both processes start through the one container and stop at once on a missing secret file."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.business_services.health.health_service import HealthService
from src.business_services.ledger.ledger_service import LedgerService
from src.infra_services.check_runner_service import CheckRunnerService
from src.infra_services.desk_service import DeskService
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService
from src.di.dependency_container import configure_container
from tests._helpers.process_environment import (
    fresh_container,
    write_database_settings,
    write_desk_settings,
    write_github_settings,
    write_paperclip_settings,
    write_operator_token,
)

_ENTRY_MODULES = ("src.main", "src.worker_main")
_START_TIMEOUT_SECONDS = 60


@pytest.mark.parametrize("module", _ENTRY_MODULES)
def test_an_entry_point_stops_and_names_a_missing_secret_file(module: str, tmp_path: Path) -> None:
    missing = tmp_path / "operator-token"
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("OPERATOR_")
    }
    environment["OPERATOR_TOKEN_FILE"] = str(missing)
    finished = subprocess.run(
        [sys.executable, "-m", module],
        env=environment,
        capture_output=True,
        text=True,
        timeout=_START_TIMEOUT_SECONDS,
        check=False,
    )
    assert finished.returncode != 0
    assert str(missing) in finished.stderr


def test_the_container_builds_every_service_both_processes_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_operator_token(tmp_path, monkeypatch)
    write_database_settings(tmp_path, monkeypatch)
    write_paperclip_settings(tmp_path, monkeypatch)
    write_github_settings(tmp_path, monkeypatch)
    write_desk_settings(tmp_path, monkeypatch)
    with fresh_container():
        container = configure_container()
        assert configure_container() is container
        assert isinstance(container.get(HealthService), HealthService)
        assert isinstance(container.get(LedgerService), LedgerService)
        assert isinstance(container.get(PaperclipService), PaperclipService)
        assert isinstance(container.get(GitHubAppService), GitHubAppService)
        assert isinstance(container.get(DeskService), DeskService)
        assert isinstance(container.get(CheckRunnerService), CheckRunnerService)
