"""The ledger on the deployed Postgres, as the runtime role: append-only, one entry per key.

Runs under make verify against the stack make deploy brought up; the POSTGRES_* settings name
that stack's database and the runtime role's password file.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from src.business_services.ledger.ledger_service import LedgerService
from src.configs.base_settings import BaseSettings
from src.database.postgres.repository.ledger_repository import LedgerRepository
from src.infra_services.postgres_service import PostgresService
from src.models.ledger_models import LedgerEntryDraft, LedgerEntryType, VersionStamp

_STAMP = VersionStamp(
    pin="v3.0.0-rc.7@7a1dd09", paperclip_build="a665ed6", mandate_release="integration"
)


@pytest.fixture
async def postgres() -> AsyncGenerator[PostgresService]:
    BaseSettings.clear_instances()
    service = PostgresService()
    await service.initialize()
    yield service
    await service.close()


def _draft(key: str) -> LedgerEntryDraft:
    return LedgerEntryDraft(
        idempotency_key=key,
        entry_type=LedgerEntryType.OPERATOR_TRIGGER,
        programme="integration",
        initiative="INIT-INTEGRATION-001",
        actor="integration-test",
        version_stamp=_STAMP,
        payload={"reason": "ledger integration test"},
    )


@pytest.mark.req("LED-03")
async def test_recording_one_key_twice_writes_one_entry(postgres: PostgresService) -> None:
    ledger = LedgerService(LedgerRepository(postgres.session_factory()))
    key = f"integration/-/-/1/{uuid.uuid4()}"
    first = await ledger.record(_draft(key))
    again = await ledger.record(_draft(key))
    assert again.sequence == first.sequence
    assert [e.idempotency_key for e in await ledger.entries()].count(key) == 1
    assert (await ledger.verify()).intact


@pytest.mark.req("LED-01")
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ledger.entries SET actor = 'someone-else'",
        "DELETE FROM ledger.entries",
        "TRUNCATE ledger.entries",
        "INSERT INTO ledger.entries (sequence, idempotency_key, entry_type, programme, actor, "
        "version_stamp, payload, previous_hash, entry_hash) VALUES (1, 'k', 't', 'p', 'a', "
        "'{}', '{}', 'x', 'y')",
    ],
)
async def test_the_runtime_role_cannot_change_the_ledger(
    postgres: PostgresService, statement: str
) -> None:
    ledger = LedgerService(LedgerRepository(postgres.session_factory()))
    await ledger.record(_draft(f"integration/-/-/1/{uuid.uuid4()}"))
    session_factory = postgres.session_factory()
    with pytest.raises(DBAPIError):
        async with session_factory() as session, session.begin():
            await session.execute(text(statement))
