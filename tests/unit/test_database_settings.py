"""The database is named by purpose; Mandate refuses any other name at start (KD, 9 Dec 2026)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from src.configs.base_settings import BaseSettings
from src.configs.postgres_settings import PostgresSettings
from src.infra_services.postgres_service import head_revision
from tests._helpers.process_environment import write_database_settings


@pytest.mark.parametrize("name", ["mandate_verify_g2", "mandate_walk_01"])
def test_a_verify_or_walk_database_is_accepted(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_database_settings(tmp_path, monkeypatch)
    monkeypatch.setenv("POSTGRES_DB", name)
    BaseSettings.clear_instances()
    assert PostgresSettings.get_instance().db == name


@pytest.mark.parametrize(
    "name",
    ["mandate", "ledger", "postgres", "mandate_verify_", "mandate_walk_", "verify_mandate_x"],
)
def test_any_other_database_name_is_refused(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_database_settings(tmp_path, monkeypatch)
    monkeypatch.setenv("POSTGRES_DB", name)
    BaseSettings.clear_instances()
    with pytest.raises(ValidationError, match="mandate_verify_ or mandate_walk_"):
        PostgresSettings.get_instance()


def test_the_code_has_exactly_one_head_revision() -> None:
    assert len(head_revision("postgres_migrations")) == 12
