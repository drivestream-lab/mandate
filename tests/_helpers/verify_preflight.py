"""Verify preflight: checks Postgres is up before running verify tests."""

import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from src.configs.postgres_settings import PostgresSettings


async def check_postgres() -> None:
    s = PostgresSettings.get_instance()
    engine = create_async_engine(s.sqlalchemy_database_uri)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    finally:
        await engine.dispose()
    print("ok: postgres reachable")


async def main() -> None:
    results = await asyncio.gather(check_postgres(), return_exceptions=True)
    failures = [r for r in results if isinstance(r, BaseException)]
    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
