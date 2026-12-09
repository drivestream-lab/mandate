"""Settings read secrets from files and refuse a missing or empty file, naming it."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from src.configs.operator_settings import OperatorSettings
from src.configs.secret_file import MissingSecretFileError, read_secret_file
from tests._helpers.process_environment import fresh_container, write_operator_token


def test_a_secret_is_read_from_its_file_without_surrounding_whitespace(tmp_path: Path) -> None:
    secret = tmp_path / "token"
    secret.write_text("  value\n", encoding="utf-8")
    assert read_secret_file(secret).get_secret_value() == "value"


def test_a_missing_secret_file_is_refused_with_its_path(tmp_path: Path) -> None:
    missing = tmp_path / "absent"
    with pytest.raises(MissingSecretFileError, match=str(missing)):
        read_secret_file(missing)


def test_an_empty_secret_file_is_refused(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(MissingSecretFileError, match="empty"):
        read_secret_file(empty)


def test_settings_refuse_a_secret_path_whose_file_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPERATOR_TOKEN_FILE", str(tmp_path / "absent"))
    with fresh_container(), pytest.raises(ValidationError, match="absent"):
        OperatorSettings.get_instance()


def test_settings_hold_the_path_and_read_the_token_from_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token_file = write_operator_token(tmp_path, monkeypatch)
    with fresh_container():
        settings = OperatorSettings.get_instance()
        assert settings.token_file == token_file
        assert settings.token().get_secret_value() == "unit-test-operator-token"
        assert "unit-test-operator-token" not in repr(settings)
