"""work item contract pin, stop reason and artifacts

runner.work_items gains the pinned contract tag, the commit it resolved to, the stop reason and
who stopped the item. A trigger refuses any change to the tag or commit once the row exists, for
every role, so an item finishes on the version it started on. runner.work_items must hold no
rows when this runs (nothing wrote to it before); the migration refuses otherwise rather than
invent a pin.

runner.work_item_artifacts records each artifact a step produced: work item, name, path, author,
the contract version it applies to, whether it passed its schema, and when it was recorded. The
runtime role gets select and insert only, so an artifact record is never edited or removed.

Revision ID: 3c7e91a5d2b8
Revises: 124cdf11d411
Create Date: 2026-11-30 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '3c7e91a5d2b8'
down_revision: Union[str, Sequence[str], None] = '124cdf11d411'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM runner.work_items) THEN "
        "RAISE EXCEPTION 'runner.work_items holds rows that have no contract pin'; "
        "END IF; END $$"
    )
    op.add_column('work_items', sa.Column('contract_tag', sa.Text(), nullable=False), schema='runner')
    op.add_column('work_items', sa.Column('contract_commit', sa.Text(), nullable=False), schema='runner')
    op.add_column('work_items', sa.Column('stop_reason', sa.Text(), nullable=True), schema='runner')
    op.add_column('work_items', sa.Column('stopped_by', sa.Text(), nullable=True), schema='runner')
    op.create_table('work_item_artifacts',
    sa.Column('work_item_id', sa.UUID(), nullable=False),
    sa.Column('artifact_name', sa.Text(), nullable=False),
    sa.Column('path', sa.Text(), nullable=False),
    sa.Column('author', sa.Text(), nullable=False),
    sa.Column('contract_version', sa.Text(), nullable=False),
    sa.Column('schema_valid', sa.Boolean(), nullable=False),
    sa.Column('recorded_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('clock_timestamp()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False, comment='Unique identifier for the record'),
    sa.Column('created_at', sa.TIMESTAMP(timezone=True), nullable=False, comment='Timestamp (UTC) when record was created'),
    sa.Column('updated_at', sa.TIMESTAMP(timezone=True), nullable=True, comment='Timestamp (UTC) when record was last updated'),
    sa.ForeignKeyConstraint(['work_item_id'], ['runner.work_items.work_item_id'], ),
    sa.PrimaryKeyConstraint('id'),
    schema='runner'
    )
    op.create_index(op.f('ix_runner_work_item_artifacts_work_item_id'), 'work_item_artifacts', ['work_item_id'], unique=False, schema='runner')

    op.execute(
        """
        CREATE FUNCTION runner.keep_contract_pin() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $fn$
        BEGIN
            IF NEW.contract_tag IS DISTINCT FROM OLD.contract_tag
               OR NEW.contract_commit IS DISTINCT FROM OLD.contract_commit
               OR NEW.work_item_id IS DISTINCT FROM OLD.work_item_id THEN
                RAISE EXCEPTION 'a work item keeps the contract it started on'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF OLD.stop_reason IS NOT NULL
               AND (NEW.state IS DISTINCT FROM OLD.state
                    OR NEW.stop_reason IS DISTINCT FROM OLD.stop_reason
                    OR NEW.stopped_by IS DISTINCT FROM OLD.stopped_by) THEN
                RAISE EXCEPTION 'a stopped work item keeps its stop'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END
        $fn$
        """
    )
    op.execute(
        "CREATE TRIGGER work_items_keep_contract_pin BEFORE UPDATE ON runner.work_items "
        "FOR EACH ROW EXECUTE FUNCTION runner.keep_contract_pin()"
    )
    op.execute("ALTER FUNCTION runner.keep_contract_pin() OWNER TO mandate_owner")
    # The table is created by whoever runs the migration, so name its owner and the runtime
    # role's rights here: it records an artifact and reads it back, and never edits or removes one.
    op.execute("ALTER TABLE runner.work_item_artifacts OWNER TO mandate_owner")
    op.execute("REVOKE ALL ON runner.work_item_artifacts FROM mandate_app")
    op.execute("GRANT SELECT, INSERT ON runner.work_item_artifacts TO mandate_app")
    # A deleted item could be inserted again with another pin, so the runtime role cannot
    # delete or truncate work items.
    op.execute("REVOKE DELETE, TRUNCATE ON runner.work_items FROM mandate_app")


def downgrade() -> None:
    """Downgrade schema. Refuses while artifacts, pins or stops hold data."""
    op.execute("LOCK TABLE runner.work_items, runner.work_item_artifacts IN ACCESS EXCLUSIVE MODE")
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM runner.work_item_artifacts) "
        "OR EXISTS (SELECT 1 FROM runner.work_items) THEN "
        "RAISE EXCEPTION 'refusing to drop artifacts, contract pins and stops that hold data'; "
        "END IF; END $$"
    )
    op.execute("GRANT DELETE ON runner.work_items TO mandate_app")
    op.execute("DROP TRIGGER work_items_keep_contract_pin ON runner.work_items")
    op.execute("DROP FUNCTION runner.keep_contract_pin()")
    op.drop_index(op.f('ix_runner_work_item_artifacts_work_item_id'), table_name='work_item_artifacts', schema='runner')
    op.drop_table('work_item_artifacts', schema='runner')
    op.drop_column('work_items', 'stopped_by', schema='runner')
    op.drop_column('work_items', 'stop_reason', schema='runner')
    op.drop_column('work_items', 'contract_commit', schema='runner')
    op.drop_column('work_items', 'contract_tag', schema='runner')
