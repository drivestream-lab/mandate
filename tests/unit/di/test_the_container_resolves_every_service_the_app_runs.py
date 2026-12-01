"""The production container builds every service the app runs, binds each one explicitly, and
the start-up wiring check names what it cannot build. Construction only: nothing connects."""

from pathlib import Path

import pytest
from injector import Injector
from pydantic import BaseModel, ValidationError

from src.configs.base_settings import BaseSettings
from src.di.dependency_container import configure_container, reset_container
from src.di.modules.business_services_module import BusinessServicesModule
from src.di.modules.config_module import ConfigModule
from src.di.modules.infra_module import InfraModule
from src.di.modules.repository_module import RepositoryModule
from src.di.modules.runner_module import RunnerModule
from src.di.wiring import (
    REQUIRED_SERVICES,
    WiringError,
    gate_check_faults,
    settings_faults,
    unresolved_faults,
    verify_wiring,
)
from src.models.reviewers_models import EnforcementProfileType

pytestmark = [pytest.mark.req("REQ-21"), pytest.mark.req("REQ-63")]


@pytest.fixture
def deployment_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("app-id", "installation-id", "key", "token"):
        (tmp_path / name).write_text("x")
    for name, value in {
        "PAPERCLIP_BASE_URL": "http://paperclip.invalid",
        "PAPERCLIP_COMPANY_ID": "company",
        "PAPERCLIP_AGENT_ID": "agent",
        "PAPERCLIP_TOKEN_FILE": str(tmp_path / "token"),
        "GITHUB_APP_APP_ID_FILE": str(tmp_path / "app-id"),
        "GITHUB_APP_INSTALLATION_ID_FILE": str(tmp_path / "installation-id"),
        "GITHUB_APP_PRIVATE_KEY_FILE": str(tmp_path / "key"),
        "RUNNER_POLL_ISSUE_IDS": '["an-issue"]',
    }.items():
        monkeypatch.setenv(name, value)
    BaseSettings.clear_instances()
    reset_container()


def test_every_required_service_resolves_and_the_gate_check_holds_reviewers(
    deployment_settings: None,
) -> None:
    report = verify_wiring(configure_container())

    assert report.reviewers_held
    assert report.profile is EnforcementProfileType.MANDATE
    assert len(report.resolved) == len(REQUIRED_SERVICES)


def test_a_missing_setting_stops_the_start_and_names_the_service(
    deployment_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_APP_PRIVATE_KEY_FILE")
    BaseSettings.clear_instances()
    reset_container()

    with pytest.raises(WiringError) as refusal:
        verify_wiring(configure_container())

    assert refusal.value.faults
    assert all("cannot be resolved (" in fault for fault in refusal.value.faults)


def test_no_required_service_is_left_to_auto_binding(deployment_settings: None) -> None:
    container = Injector(
        [
            ConfigModule(),
            InfraModule(),
            RepositoryModule(),
            BusinessServicesModule(),
            RunnerModule(),
        ],
        auto_bind=False,
    )

    assert len(verify_wiring(container).resolved) == len(REQUIRED_SERVICES)


class _Needs(BaseModel):
    count: int


def test_an_unresolved_service_is_a_fault_and_a_settings_error_names_fields_not_values() -> None:
    with pytest.raises(ValidationError) as invalid:
        _Needs.model_validate({"count": "secret-value"})
    faults = unresolved_faults({"A": None, "B": invalid.value, "C": RuntimeError("leak")})

    assert len(faults) == 2
    assert "count" in faults[0] and "secret-value" not in faults[0]
    assert faults[1] == "C cannot be resolved (RuntimeError)"


def test_a_gate_check_without_reviewers_or_off_the_mandate_profile_is_a_fault() -> None:
    assert gate_check_faults(True, EnforcementProfileType.MANDATE) == ()
    assert len(gate_check_faults(False, EnforcementProfileType.MANDATE)) == 1
    assert len(gate_check_faults(True, EnforcementProfileType.GITHUB)) == 1


def test_nothing_to_run_is_a_fault() -> None:
    assert len(settings_faults((), ("a",), ("b",))) == 1
    assert settings_faults(("issue",), ("a",), ("b",)) == ()


def test_one_person_as_outline_lead_and_holder_is_a_fault_naming_the_id() -> None:
    faults = settings_faults(("issue",), ("a", "b"), ("b", "c"))

    assert len(faults) == 1
    assert "b" in faults[0]
    assert "a," not in faults[0]


def test_an_overlap_in_the_environment_stops_the_start(
    deployment_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUNNER_OUTLINE_LEADS", '["same"]')
    monkeypatch.setenv("RUNNER_OUTLINE_HOLDERS", '["same"]')
    BaseSettings.clear_instances()
    reset_container()

    with pytest.raises(WiringError):
        verify_wiring(configure_container())
