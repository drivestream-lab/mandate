"""Settings environments for unit tests: secret files in a temporary directory, never real ones."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from src.di.dependency_container import reset_container


@contextmanager
def fresh_container() -> Generator[None]:
    """Forget the container and loaded settings before and after the block."""
    reset_container()
    try:
        yield
    finally:
        reset_container()


def write_operator_token(directory: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A throwaway operator token file, named in the environment as the settings expect."""
    token_file = directory / "operator-token"
    token_file.write_text("unit-test-operator-token\n", encoding="utf-8")
    monkeypatch.setenv("OPERATOR_TOKEN_FILE", str(token_file))
    return token_file


def write_database_settings(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Throwaway Postgres settings: enough to build the container, never to connect."""
    password_file = directory / "postgres-app-password"
    password_file.write_text("unit-test-password\n", encoding="utf-8")
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "mandate_verify_unit")
    monkeypatch.setenv("POSTGRES_PASSWORD_FILE", str(password_file))


def write_paperclip_settings(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Throwaway Paperclip settings: enough to build the container, never to connect."""
    key_file = directory / "paperclip-board-key"
    key_file.write_text("unit-test-board-key\n", encoding="utf-8")
    monkeypatch.setenv("PAPERCLIP_HOST", "127.0.0.1")
    monkeypatch.setenv("PAPERCLIP_COMPANY_ID", "unit-test-company")
    monkeypatch.setenv("PAPERCLIP_BOARD_KEY_FILE", str(key_file))


def write_github_settings(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Throwaway App directories: enough to build the container, never to mint a token."""
    monkeypatch.setenv("GITHUB_OWNER", "unit-test-owner")
    monkeypatch.setenv("GITHUB_SANDBOX_REPOS", "mandate-sandbox-unit")
    for role in ("forge", "gate", "read", "held"):
        app_dir = directory / f"github-{role}-app"
        app_dir.mkdir()
        (app_dir / "github-app-id").write_text("1\n", encoding="utf-8")
        (app_dir / "github-app-installation-id").write_text("2\n", encoding="utf-8")
        (app_dir / "unit-test.pem").write_text("not a key\n", encoding="utf-8")
        monkeypatch.setenv(f"GITHUB_{role.upper()}_APP_DIR", str(app_dir))


def write_desk_settings(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESK_ROOT", str(directory / "desks"))


def write_temporal_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEMPORAL_HOST", "127.0.0.1")
    monkeypatch.setenv("TEMPORAL_NAMESPACE", "unit-test")
    monkeypatch.setenv("TEMPORAL_TASK_QUEUE", "unit-test")


def write_full_settings(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every settings class's throwaway values: enough to build the container, never to connect."""
    write_operator_token(directory, monkeypatch)
    write_database_settings(directory, monkeypatch)
    write_paperclip_settings(directory, monkeypatch)
    write_github_settings(directory, monkeypatch)
    write_desk_settings(directory, monkeypatch)
    write_temporal_settings(monkeypatch)
    write_mcp_and_programme_settings(directory, monkeypatch)


def write_mcp_and_programme_settings(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    token_file = directory / "connector-token"
    token_file.write_text("unit-test-connector-token\n", encoding="utf-8")
    monkeypatch.setenv("MCP_CONNECTOR_TOKEN_FILE", str(token_file))
    monkeypatch.setenv("PROGRAMME_NAME", "mandate-sandbox")
    monkeypatch.setenv("PROGRAMME_META_REPO", "mandate-sandbox-unit")
