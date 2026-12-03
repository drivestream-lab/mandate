"""An API without GitHub settings or without its credential files starts, says which clients are
closed, and does not pretend they are open."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from injector import Injector

from src.configs.base_settings import BaseSettings
from src.di.dependency_container import container_modules
from src.di.wiring import WiringError, initialize_api_clients, verify_api_clients
from src.infra_services.github_app_service import GitHubAppService
from src.infra_services.paperclip_service import PaperclipService

pytestmark = pytest.mark.req("REQ-23")


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    BaseSettings.clear_instances()
    yield
    BaseSettings.clear_instances()


def test_a_missing_setting_and_a_missing_key_file_leave_clients_closed_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "GITHUB_APP_APP_ID_FILE",
        "GITHUB_APP_INSTALLATION_ID_FILE",
        "GITHUB_APP_PRIVATE_KEY_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FLEET_PAPERCLIP_BASE_URL", "http://paperclip.invalid")
    monkeypatch.setenv("FLEET_PROVISIONER_KEY_FILE", str(tmp_path / "no-such-key"))
    monkeypatch.setenv("FLEET_COORDINATOR_KEYS_DIR", str(tmp_path / "coordinators"))
    monkeypatch.setenv("FLEET_CATALOGUE_COMMIT", "a" * 40)
    injector = Injector(container_modules(), auto_bind=False)
    closed = asyncio.run(initialize_api_clients(injector))
    assert set(closed) == {"GitHubAppService", "PaperclipProvisioningService"}
    verify_api_clients(injector, closed)


def test_a_configured_client_that_was_never_opened_stops_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("app-id", "installation-id", "private-key"):
        (tmp_path / name).write_text("x")
    monkeypatch.setenv("GITHUB_APP_APP_ID_FILE", str(tmp_path / "app-id"))
    monkeypatch.setenv("GITHUB_APP_INSTALLATION_ID_FILE", str(tmp_path / "installation-id"))
    monkeypatch.setenv("GITHUB_APP_PRIVATE_KEY_FILE", str(tmp_path / "private-key"))
    injector = Injector(container_modules(), auto_bind=False)
    assert not injector.get(GitHubAppService).is_initialised
    with pytest.raises(WiringError, match="GitHubAppService is configured but was not initialised"):
        verify_api_clients(injector, ["PaperclipProvisioningService"])


def test_a_half_set_github_configuration_stops_the_start_and_names_the_missing_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "app-id").write_text("x")
    monkeypatch.setenv("GITHUB_APP_APP_ID_FILE", str(tmp_path / "app-id"))
    monkeypatch.delenv("GITHUB_APP_INSTALLATION_ID_FILE", raising=False)
    monkeypatch.delenv("GITHUB_APP_PRIVATE_KEY_FILE", raising=False)
    injector = Injector(container_modules(), auto_bind=False)
    with pytest.raises(Exception, match="installation_id_file"):
        asyncio.run(initialize_api_clients(injector))


def test_a_half_set_static_paperclip_configuration_stops_the_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "key").write_text("x")
    monkeypatch.setenv("FLEET_PAPERCLIP_BASE_URL", "http://paperclip.invalid")
    monkeypatch.setenv("FLEET_PROVISIONER_KEY_FILE", str(tmp_path / "key"))
    monkeypatch.setenv("FLEET_COORDINATOR_KEYS_DIR", str(tmp_path / "c"))
    monkeypatch.setenv("FLEET_CATALOGUE_COMMIT", "a" * 40)
    monkeypatch.setenv("PAPERCLIP_BASE_URL", "http://paperclip.invalid")
    monkeypatch.setenv("PAPERCLIP_COMPANY_ID", "company")
    monkeypatch.setenv("PAPERCLIP_AGENT_ID", "agent")
    monkeypatch.delenv("PAPERCLIP_TOKEN_FILE", raising=False)  # one typo away from complete
    injector = Injector(container_modules(), auto_bind=False)
    with pytest.raises(Exception, match="token_file"):
        injector.get(PaperclipService)
