"""Appends to and reads ledger.entries as the runtime role. Maps rows to ledger models."""

from collections.abc import Callable

from sqlalchemy import func, select, text

from src.database.postgres.schema.ledger_entry_schema import LedgerEntrySchema
from src.infra_services.postgres_service import PostgresSessionFactory
from src.models.ledger_models import (
    GENESIS_HASH,
    LedgerEntryDraft,
    SealedLedgerEntry,
    StoredLedgerEntry,
    VersionStamp,
)

_CHAIN_LOCK = 0x6C6564676572
"""The advisory lock every append takes, so appends link one after another."""

Sealer = Callable[[LedgerEntryDraft, str], SealedLedgerEntry]


class LedgerRepository:
    def __init__(self, session_factory: PostgresSessionFactory) -> None:
        self._session_factory = session_factory

    async def append(self, draft: LedgerEntryDraft, seal: Sealer) -> StoredLedgerEntry:
        """The entry for the draft's idempotency key: the one already there, or a new one sealed
        onto the current head. One transaction holds the chain lock throughout."""
        async with self._session_factory() as session, session.begin():
            await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _CHAIN_LOCK})
            existing = await session.scalar(
                select(LedgerEntrySchema).where(
                    LedgerEntrySchema.idempotency_key == draft.idempotency_key
                )
            )
            if existing is not None:
                return _to_model(existing)
            head = await session.scalar(
                select(LedgerEntrySchema.entry_hash)
                .order_by(LedgerEntrySchema.sequence.desc())
                .limit(1)
            )
            sealed = seal(draft, head or GENESIS_HASH)
            row = LedgerEntrySchema(
                idempotency_key=sealed.idempotency_key,
                entry_type=sealed.entry_type.value,
                programme=sealed.programme,
                initiative=sealed.initiative,
                lane=sealed.lane,
                step=sealed.step,
                actor=sealed.actor,
                authoriser=sealed.authoriser,
                approval_id=sealed.approval_id,
                version_stamp=sealed.version_stamp.model_dump(mode="json"),
                payload=sealed.payload,
                previous_hash=sealed.previous_hash,
                entry_hash=sealed.entry_hash,
            )
            session.add(row)
            await session.flush()
            await session.refresh(row)
            return _to_model(row)

    async def entries(self, initiative: str | None = None) -> list[StoredLedgerEntry]:
        """Every entry in sequence order, or an initiative's."""
        query = select(LedgerEntrySchema).order_by(LedgerEntrySchema.sequence)
        if initiative is not None:
            query = query.where(LedgerEntrySchema.initiative == initiative)
        async with self._session_factory() as session:
            rows = (await session.scalars(query)).all()
        return [_to_model(row) for row in rows]

    async def programme_entries(self, programme: str) -> list[StoredLedgerEntry]:
        """A programme's own entries (hiring and readiness), not its initiatives'."""
        query = (
            select(LedgerEntrySchema)
            .where(LedgerEntrySchema.programme == programme)
            .where(LedgerEntrySchema.initiative.is_(None))
            .order_by(LedgerEntrySchema.sequence)
        )
        async with self._session_factory() as session:
            rows = (await session.scalars(query)).all()
        return [_to_model(row) for row in rows]

    async def count(self) -> int:
        async with self._session_factory() as session:
            found = await session.scalar(select(func.count()).select_from(LedgerEntrySchema))
        return found or 0


def _to_model(row: LedgerEntrySchema) -> StoredLedgerEntry:
    return StoredLedgerEntry.model_validate(
        {
            "sequence": row.sequence,
            "recorded_at": row.recorded_at,
            "idempotency_key": row.idempotency_key,
            "entry_type": row.entry_type,
            "programme": row.programme,
            "initiative": row.initiative,
            "lane": row.lane,
            "step": row.step,
            "actor": row.actor,
            "authoriser": row.authoriser,
            "approval_id": row.approval_id,
            "version_stamp": VersionStamp.model_validate(row.version_stamp),
            "payload": row.payload,
            "previous_hash": row.previous_hash,
            "entry_hash": row.entry_hash,
        }
    )
