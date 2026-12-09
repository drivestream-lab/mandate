"""Postgres settings (prefix POSTGRES). Passwords are read from files, never the environment."""

from pathlib import Path
from typing import ClassVar
from urllib.parse import quote_plus

from pydantic import Field, field_validator

from src.configs.base_settings import BaseSettings
from src.configs.secret_file import SecretFilePath, read_secret_file


class MigrationRoleNotConfiguredError(ValueError):
    """The migration script was run without the owner role's settings."""


DATABASE_PURPOSE_PREFIXES = ("mandate_verify_", "mandate_walk_")


class PostgresSettings(BaseSettings):
    PREFIX: ClassVar[str] = "POSTGRES"

    host: str = Field(description="Postgres host")
    port: int = Field(default=5432)
    db: str = Field(
        description="The database, named by purpose: mandate_verify_<label> or mandate_walk_<label>"
    )
    user: str = Field(default="mandate_app", description="The runtime role")
    password_file: SecretFilePath = Field(description="File holding the runtime role's password")
    migration_user: str | None = Field(
        default=None, description="The owner role; read only by the human-run migration script"
    )
    migration_password_file: Path | None = Field(default=None)
    pool_size: int = Field(default=5, ge=1)
    migrations_dir: Path = Field(
        default=Path("postgres_migrations"),
        description="The Alembic scripts, read to know the head revision the code needs",
    )

    @field_validator("db")
    @classmethod
    def named_by_purpose(cls, db: str) -> str:
        """Mandate only ever opens a verify or walk database (KD, 9 Dec 2026)."""
        label_ok = any(db.startswith(p) and len(db) > len(p) for p in DATABASE_PURPOSE_PREFIXES)
        if not label_ok:
            raise ValueError(
                f"POSTGRES_DB={db!r} is refused: it must start with mandate_verify_ or mandate_walk_ "
                "and carry a label"
            )
        return db

    def runtime_url(self) -> str:
        """The asyncpg URL of the runtime role."""
        password = quote_plus(read_secret_file(self.password_file).get_secret_value())
        return f"postgresql+asyncpg://{self.user}:{password}@{self.host}:{self.port}/{self.db}"

    def migration_url(self) -> str:
        """The psycopg2 URL of the owner role; the runtime role never migrates."""
        if self.migration_user is None or self.migration_password_file is None:
            raise MigrationRoleNotConfiguredError(
                "POSTGRES_MIGRATION_USER and POSTGRES_MIGRATION_PASSWORD_FILE must be set"
            )
        secret = read_secret_file(self.migration_password_file).get_secret_value()
        return (
            f"postgresql+psycopg2://{self.migration_user}:{quote_plus(secret)}"
            f"@{self.host}:{self.port}/{self.db}"
        )
