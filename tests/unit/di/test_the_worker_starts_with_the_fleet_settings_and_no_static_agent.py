"""A worker with the fleet settings and no PAPERCLIP_AGENT_ID starts: Mandate's agent is the
Delivery Coordinator onboarding creates, so its client has no identity until one is enrolled."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from injector import Injector

from src.configs.base_settings import BaseSettings
from src.di.dependency_container import container_modules
from src.di.wiring import WiringScopeType, verify_wiring
from src.infra_services.paperclip_service import PaperclipNotBoundError, PaperclipService

pytestmark = pytest.mark.req("REQ-23")


def _files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, static: bool) -> None:
    for name in ("app-id", "installation-id", "private-key", "key"):
        (tmp_path / name).write_text("x")
    for prefix in ("GITHUB_APP", "GITHUB_FORGE"):
        monkeypatch.setenv(f"{prefix}_APP_ID_FILE", str(tmp_path / "app-id"))
        monkeypatch.setenv(f"{prefix}_INSTALLATION_ID_FILE", str(tmp_path / "installation-id"))
        monkeypatch.setenv(f"{prefix}_PRIVATE_KEY_FILE", str(tmp_path / "private-key"))
    monkeypatch.setenv("FLEET_PAPERCLIP_BASE_URL", "http://paperclip.invalid")
    monkeypatch.setenv("FLEET_PROVISIONER_KEY_FILE", str(tmp_path / "key"))
    monkeypatch.setenv("FLEET_COORDINATOR_KEYS_DIR", str(tmp_path / "coordinators"))
    monkeypatch.setenv("FLEET_CATALOGUE_COMMIT", "a" * 40)
    for name in ("BASE_URL", "COMPANY_ID", "AGENT_ID", "TOKEN_FILE"):
        monkeypatch.delenv(f"PAPERCLIP_{name}", raising=False)
    if static:
        monkeypatch.setenv("PAPERCLIP_BASE_URL", "http://paperclip.invalid")
        monkeypatch.setenv("PAPERCLIP_COMPANY_ID", "company")
        monkeypatch.setenv("PAPERCLIP_AGENT_ID", "agent")
        monkeypatch.setenv("PAPERCLIP_TOKEN_FILE", str(tmp_path / "key"))


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    BaseSettings.clear_instances()
    yield
    BaseSettings.clear_instances()


def test_with_no_static_agent_the_worker_wires_and_its_client_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _files(tmp_path, monkeypatch, static=False)
    injector = Injector(container_modules(), auto_bind=False)
    verify_wiring(injector, WiringScopeType.WORKER)
    paperclip = injector.get(PaperclipService)
    assert not paperclip.is_bound and not paperclip.is_initialised
    with pytest.raises(PaperclipNotBoundError):
        _ = paperclip.agent_id


def test_the_static_lab_setting_still_gives_the_client_its_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _files(tmp_path, monkeypatch, static=True)
    injector = Injector(container_modules(), auto_bind=False)
    verify_wiring(injector, WiringScopeType.WORKER)
    assert injector.get(PaperclipService).agent_id == "agent"


def test_with_neither_configured_the_worker_refuses_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _files(tmp_path, monkeypatch, static=False)
    monkeypatch.delenv("FLEET_PAPERCLIP_BASE_URL")
    with pytest.raises(Exception, match="paperclip_base_url|PaperclipService"):
        verify_wiring(Injector(container_modules(), auto_bind=False), WiringScopeType.WORKER)
