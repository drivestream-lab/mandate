"""The wiring check names what is missing or misconfigured and passes a complete wiring."""

from pathlib import Path

import pytest
from injector import Injector

from src.di.dependency_container import container_modules
from src.di.modules.business_services_module import BusinessServicesModule
from src.di.modules.config_module import ConfigModule
from src.di.modules.infra_module import InfraModule
from src.di.modules.repository_module import RepositoryModule
from src.di.wiring import WiringError, WiringScopeType, verify_wiring


@pytest.fixture
def worker_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings that only name files and ids: nothing is read or called when services are built."""
    for name in ("app-id", "installation-id", "private-key", "paperclip-token"):
        (tmp_path / name).write_text("x")
    monkeypatch.setenv("GITHUB_APP_APP_ID_FILE", str(tmp_path / "app-id"))
    monkeypatch.setenv("GITHUB_APP_INSTALLATION_ID_FILE", str(tmp_path / "installation-id"))
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY_FILE", str(tmp_path / "private-key"))
    for key in ("APP_ID", "INSTALLATION_ID", "PRIVATE_KEY"):
        monkeypatch.setenv(
            f"GITHUB_FORGE_{key}_FILE", str(tmp_path / key.lower().replace("_", "-"))
        )
    monkeypatch.setenv("PAPERCLIP_BASE_URL", "http://paperclip.invalid")
    monkeypatch.setenv("PAPERCLIP_COMPANY_ID", "company")
    monkeypatch.setenv("PAPERCLIP_AGENT_ID", "agent")
    monkeypatch.setenv("PAPERCLIP_TOKEN_FILE", str(tmp_path / "paperclip-token"))
    monkeypatch.setenv("FLEET_PAPERCLIP_BASE_URL", "http://paperclip.invalid")
    monkeypatch.setenv("FLEET_PROVISIONER_KEY_FILE", str(tmp_path / "paperclip-token"))
    monkeypatch.setenv("FLEET_COORDINATOR_KEYS_DIR", str(tmp_path / "coordinators"))
    monkeypatch.setenv("FLEET_CATALOGUE_COMMIT", "a" * 40)


def test_a_complete_wiring_passes_for_the_worker_and_the_app(worker_settings: None) -> None:
    injector = Injector(container_modules(), auto_bind=False)
    verify_wiring(injector, WiringScopeType.WORKER)
    verify_wiring(injector, WiringScopeType.APP)


def test_the_app_needs_no_github_or_paperclip_settings() -> None:
    verify_wiring(Injector(container_modules(), auto_bind=False), WiringScopeType.APP)


def test_a_service_nobody_bound_stops_the_start() -> None:
    injector = Injector(
        [ConfigModule(), InfraModule(), RepositoryModule()],
        auto_bind=False,
    )
    with pytest.raises(WiringError) as stopped:
        verify_wiring(injector, WiringScopeType.APP)
    assert any(p.startswith("LedgerAppendService") for p in stopped.value.problems)
    assert any(p.startswith("SignoffService") for p in stopped.value.problems)


def test_a_service_without_its_settings_stops_the_worker(worker_settings: None) -> None:
    modules = [ConfigModule(), InfraModule(), RepositoryModule(), BusinessServicesModule()]
    with pytest.raises(WiringError) as stopped:
        verify_wiring(Injector(modules, auto_bind=False), WiringScopeType.WORKER)
    assert any(p.startswith("AssignmentWatchService") for p in stopped.value.problems)


def test_a_service_without_its_settings_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PAPERCLIP_BASE_URL", raising=False)
    with pytest.raises(WiringError) as stopped:
        verify_wiring(Injector(container_modules(), auto_bind=False), WiringScopeType.WORKER)
    assert any(p.startswith("PaperclipService cannot be built") for p in stopped.value.problems)
