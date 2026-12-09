"""The Postgres pool of the runtime role, and the session factory repositories use."""

from contextlib import AbstractAsyncContextManager
from typing import Protocol

from alembic.config import Config
from alembic.script import ScriptDirectory
from injector import inject
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.configs.postgres_settings import PostgresSettings
from src.infra_services.base_infra_service import BaseInfraService


class PostgresSessionFactory(Protocol):
    def __call__(self) -> AbstractAsyncContextManager[AsyncSession]: ...


class PostgresNotOpenError(RuntimeError):
    """A session was asked for before the pool was opened."""


class DatabaseBehindError(RuntimeError):
    """The database is not at the revision the code needs; a person must apply migrations."""


def head_revision(migrations_dir: str) -> str:
    """The head revision of the Alembic scripts the code ships with."""
    config = Config()
    config.set_main_option("script_location", migrations_dir)
    heads = ScriptDirectory.from_config(config).get_heads()
    if len(heads) != 1:
        raise DatabaseBehindError(f"the migrations have {len(heads)} heads, not one")
    return heads[0]


class PostgresService(BaseInfraService):
    @inject
    def __init__(self) -> None:
        self._settings = PostgresSettings.get_instance()
        self._engine: AsyncEngine | None = None
        self._sessions: async_sessionmaker[AsyncSession] | None = None

    async def initialize(self) -> None:
        """Open the pool and prove it answers; a database that cannot be reached stops the start."""
        self._engine = create_async_engine(
            self._settings.runtime_url(), pool_size=self._settings.pool_size, pool_pre_ping=True
        )
        self._sessions = async_sessionmaker(self._engine, expire_on_commit=False)
        await self.require_head_revision()

    async def require_head_revision(self) -> None:
        """Stop unless the database is at the code's head revision. Mandate never migrates: a
        person applies migrations with scripts/run_postgres_migration.sh (ADR-011)."""
        head = head_revision(str(self._settings.migrations_dir))
        if self._engine is None:
            raise PostgresNotOpenError("the Postgres pool is not open")
        async with self._engine.connect() as connection:
            exists = await connection.scalar(text("SELECT to_regclass('public.alembic_version')"))
            applied = (
                await connection.scalar(text("SELECT version_num FROM public.alembic_version"))
                if exists is not None
                else None
            )
        if applied != head:
            raise DatabaseBehindError(
                f"database {self._settings.db} is at revision {applied or 'none'}, the code needs "
                f"{head}: a person must run scripts/run_postgres_migration.sh head"
            )

    async def close(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
        self._engine = None
        self._sessions = None

    async def health_check(self) -> bool:
        if self._engine is None:
            return False
        async with self._engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True

    def session_factory(self) -> PostgresSessionFactory:
        """Sessions of the runtime role; each repository call opens its own."""

        def open_session() -> AbstractAsyncContextManager[AsyncSession]:
            if self._sessions is None:
                raise PostgresNotOpenError("the Postgres pool is not open")
            return self._sessions()

        return open_session
