"""Alembic environment: autogenerate from postgres_metadata, connect as the owner role.

Run only through scripts/create_postgres_migration.sh (create, by the builder) and
scripts/run_postgres_migration.sh (apply, by a human), ADR-011.
"""

import os
import sys

from alembic import context
from sqlalchemy import create_engine, pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.configs.postgres_settings import PostgresSettings  # noqa: E402
from src.database.postgres.schema import ledger_entry_schema  # noqa: E402, F401
from src.database.postgres.schema.base_postgres_schema import postgres_metadata  # noqa: E402

target_metadata = postgres_metadata


def run_migrations_online() -> None:
    engine = create_engine(PostgresSettings.get_instance().migration_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, include_schemas=True
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("[ERROR] offline migrations are not used; run against the database")
run_migrations_online()
