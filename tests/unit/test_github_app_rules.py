"""App token freshness, the assertion's claims, and the settings' sandbox-only rule (ADR-005)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.configs.base_settings import BaseSettings
from src.configs.github_settings import GitHubSettings
from src.engine.github.token_rules import assertion_claims, token_is_fresh
from tests._helpers.process_environment import write_github_settings

_NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


def test_a_token_is_replaced_five_minutes_before_it_expires() -> None:
    assert token_is_fresh(_NOW, _NOW + timedelta(minutes=6))
    assert not token_is_fresh(_NOW, _NOW + timedelta(minutes=5))
    assert not token_is_fresh(_NOW, _NOW - timedelta(minutes=1))


def test_the_assertion_is_backdated_and_lives_under_ten_minutes() -> None:
    claims = assertion_claims("123", 1_000_000)
    assert claims == {"iat": 999_940, "exp": 1_000_540, "iss": "123"}


def test_only_sandbox_repos_are_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_github_settings(tmp_path, monkeypatch)
    monkeypatch.setenv("GITHUB_SANDBOX_REPOS", "mandate-sandbox-meta, mandate-sandbox-svc")
    BaseSettings.clear_instances()
    assert GitHubSettings.get_instance().allowed_repos() == {
        "mandate-sandbox-meta",
        "mandate-sandbox-svc",
    }
    monkeypatch.setenv("GITHUB_SANDBOX_REPOS", "mandate-sandbox-meta,mandate")
    BaseSettings.clear_instances()
    with pytest.raises(ValidationError, match="mandate-sandbox repos only"):
        GitHubSettings.get_instance()


def test_an_app_directory_without_its_key_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_github_settings(tmp_path, monkeypatch)
    (tmp_path / "github-gate-app" / "unit-test.pem").unlink()
    BaseSettings.clear_instances()
    with pytest.raises(ValidationError, match="exactly one private key"):
        GitHubSettings.get_instance()
