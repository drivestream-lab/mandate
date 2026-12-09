"""ledger.entries: append-only. The runtime role may only insert and select (ADR-011).

The migration that creates the table also grants mandate_app SELECT and a column-limited INSERT
(the sequence and recorded_at stay the database's), and adds a trigger that refuses UPDATE,
DELETE and TRUNCATE for every role unless a migration marks its own transaction for it.
"""

from datetime import datetime

from sqlalchemy import BigInteger, Identity, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from src.database.postgres.schema.base_postgres_schema import BasePostgres

LEDGER_SCHEMA = "ledger"


class LedgerEntrySchema(BasePostgres):
    __tablename__ = "entries"
    __table_args__ = {"schema": LEDGER_SCHEMA}

    sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    entry_type: Mapped[str] = mapped_column(Text)
    programme: Mapped[str] = mapped_column(Text)
    initiative: Mapped[str | None] = mapped_column(Text, index=True)
    lane: Mapped[str | None] = mapped_column(Text)
    step: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    authoriser: Mapped[str | None] = mapped_column(Text)
    approval_id: Mapped[str | None] = mapped_column(Text)
    version_stamp: Mapped[dict[str, str | None]] = mapped_column(JSONB)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    previous_hash: Mapped[str] = mapped_column(Text, unique=True)
    entry_hash: Mapped[str] = mapped_column(Text, unique=True)
    recorded_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )


class RewritePermitSchema(BasePostgres):
    """A row for the current transaction lets a migration correct ledger rows in it. Only the
    owner role can write it, and only for its own transaction."""

    __tablename__ = "rewrite_permits"
    __table_args__ = {"schema": LEDGER_SCHEMA}

    transaction_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    reason: Mapped[str] = mapped_column(Text)
    marked_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), server_default=func.now())
