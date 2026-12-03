"""fleet programmes and onboardings

A schema for the fleet capability, outside the ledger: fleet.programmes keeps the Paperclip company
each programme is enrolled in and its coordinator's key file (a path, never a key);
fleet.onboardings keeps each enrolment's state, unique by company, meta repo and input digest. The
runtime role may read, insert and update both. The ledger holds the record of each state change.

Revision ID: 9d2f4b6a1c80
Revises: 3c7e91a5d2b8
Create Date: 2026-12-03 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '9d2f4b6a1c80'
down_revision: Union[str, Sequence[str], None] = '3c7e91a5d2b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA IF NOT EXISTS fleet")
    op.execute("ALTER SCHEMA fleet OWNER TO mandate_owner")
    op.execute("REVOKE ALL ON SCHEMA fleet FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA fleet TO mandate_app")
    op.create_table('programmes',
    sa.Column('programme', sa.Text(), nullable=False),
    sa.Column('company_id', sa.Text(), nullable=False),
    sa.Column('meta_repo', sa.Text(), nullable=False),
    sa.Column('coordinator_agent_id', sa.Text(), nullable=True),
    sa.Column('coordinator_key_file', sa.Text(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False, comment='Unique identifier for the record'),
    sa.Column('created_at', sa.TIMESTAMP(timezone=True), nullable=False, comment='Timestamp (UTC) when record was created'),
    sa.Column('updated_at', sa.TIMESTAMP(timezone=True), nullable=True, comment='Timestamp (UTC) when record was last updated'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('programme'),
    schema='fleet'
    )
    op.create_table('onboardings',
    sa.Column('onboarding_id', sa.UUID(), nullable=False),
    sa.Column('programme', sa.Text(), nullable=False),
    sa.Column('company_id', sa.Text(), nullable=False),
    sa.Column('meta_repo', sa.Text(), nullable=False),
    sa.Column('input_digest', sa.Text(), nullable=False),
    sa.Column('meta_commit', sa.Text(), nullable=False),
    sa.Column('registered_by', sa.Text(), nullable=False),
    sa.Column('state', sa.Text(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.Column('claim_token', sa.UUID(), nullable=True),
    sa.Column('agent_ids', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('state_changed_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False, comment='Unique identifier for the record'),
    sa.Column('created_at', sa.TIMESTAMP(timezone=True), nullable=False, comment='Timestamp (UTC) when record was created'),
    sa.Column('updated_at', sa.TIMESTAMP(timezone=True), nullable=True, comment='Timestamp (UTC) when record was last updated'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('company_id', 'meta_repo', 'input_digest', name='onboardings_inputs'),
    sa.UniqueConstraint('onboarding_id'),
    schema='fleet'
    )
    op.create_index(op.f('ix_fleet_onboardings_programme'), 'onboardings', ['programme'], unique=False, schema='fleet')
    op.execute("ALTER TABLE fleet.programmes OWNER TO mandate_owner")
    op.execute("ALTER TABLE fleet.onboardings OWNER TO mandate_owner")
    op.execute("GRANT SELECT, INSERT, UPDATE ON fleet.programmes, fleet.onboardings TO mandate_app")


def downgrade() -> None:
    """Downgrade schema. Refuses while an enrolment is recorded."""
    op.execute("LOCK TABLE fleet.onboardings, fleet.programmes IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM fleet.onboardings) "
        "OR EXISTS (SELECT 1 FROM fleet.programmes) THEN "
        "RAISE EXCEPTION 'refusing to drop enrolments that hold data'; END IF; END $$"
    )
    op.drop_index(op.f('ix_fleet_onboardings_programme'), table_name='onboardings', schema='fleet')
    op.drop_table('onboardings', schema='fleet')
    op.drop_table('programmes', schema='fleet')
    op.execute("DROP SCHEMA fleet")
