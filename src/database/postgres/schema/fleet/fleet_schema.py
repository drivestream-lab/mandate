"""Where a programme is enrolled, and each enrolment's state. Not the ledger: a purge between
waves must not make a new wave look already done."""

import uuid

from sqlalchemy import Column, Text, TIMESTAMP, UUID, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB

from src.database.postgres.schema.base_postgres_schema import PostgresBaseModel

FLEET_SCHEMA = "fleet"


class ProgrammeSchema(PostgresBaseModel):
    """A programme, the Paperclip company it is enrolled in, and the coordinator's key file."""

    __tablename__ = "programmes"
    __table_args__ = {"schema": FLEET_SCHEMA}

    programme = Column(Text, nullable=False, unique=True)
    company_id = Column(Text, nullable=False)
    meta_repo = Column(Text, nullable=False)
    coordinator_agent_id = Column(Text, nullable=True)
    coordinator_key_file = Column(Text, nullable=True)


class OnboardingSchema(PostgresBaseModel):
    """One enrolment, unique by company, meta repo and input digest."""

    __tablename__ = "onboardings"
    __table_args__ = (
        UniqueConstraint("company_id", "meta_repo", "input_digest", name="onboardings_inputs"),
        {"schema": FLEET_SCHEMA},
    )

    onboarding_id = Column(UUID(as_uuid=True), nullable=False, unique=True, default=uuid.uuid4)
    programme = Column(Text, nullable=False, index=True)
    company_id = Column(Text, nullable=False)
    meta_repo = Column(Text, nullable=False)
    input_digest = Column(Text, nullable=False)
    meta_commit = Column(Text, nullable=False)
    registered_by = Column(Text, nullable=False)
    state = Column(Text, nullable=False)
    reason = Column(Text, nullable=True)
    detail = Column(Text, nullable=True)
    claim_token = Column(UUID(as_uuid=True), nullable=True)
    agent_ids = Column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    state_changed_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default=text("clock_timestamp()")
    )
