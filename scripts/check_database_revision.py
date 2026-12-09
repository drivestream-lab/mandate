"""make deploy's pre-check: the database answers as the runtime role and is at the code's head.

Mandate never migrates (ADR-011). When the database is behind, this stops with the command a
person runs; it prints no secret.
"""

import asyncio
import sys

from src.infra_services.postgres_service import PostgresService


async def check() -> int:
    service = PostgresService()
    try:
        await service.initialize()
    except Exception as error:  # every failure here stops the deploy with its cause
        print(f"[ERROR] database check failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    finally:
        await service.close()
    print("[OK] the database is at the code's head revision")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(check()))
