"""work item lane state

runner.work_items gains what the PM lane walk keeps on an item: the programme, the contract kind,
the initiative id minted at intake, the brief (untrusted text, stored as data), the lane status and
current node, the whole walk state as JSON and when it last changed. All are nullable: an item the
lane never touched has none. The contract pin and the stop stay as they were, with their triggers.

Revision ID: c41a7e92d5f0
Revises: 9d2f4b6a1c80
Create Date: 2026-12-03 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c41a7e92d5f0'
down_revision: Union[str, Sequence[str], None] = '9d2f4b6a1c80'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = (
    ('programme', sa.Text()),
    ('kind', sa.Text()),
    ('initiative_id', sa.Text()),
    ('brief', sa.Text()),
    ('lane_status', sa.Text()),
    ('lane_node', sa.Text()),
    ('lane_state', postgresql.JSONB()),
    ('lane_updated_at', sa.TIMESTAMP(timezone=True)),
)


def upgrade() -> None:
    """Upgrade schema."""
    for name, kind in _COLUMNS:
        op.add_column('work_items', sa.Column(name, kind, nullable=True), schema='runner')
    op.create_index(
        'work_items_initiative_id', 'work_items', ['initiative_id'], unique=True, schema='runner'
    )


def downgrade() -> None:
    """Downgrade schema. Refuses while an item holds lane state."""
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM runner.work_items WHERE lane_state IS NOT NULL) THEN "
        "RAISE EXCEPTION 'refusing to drop the lane state of work items that hold it'; "
        "END IF; END $$"
    )
    op.drop_index('work_items_initiative_id', table_name='work_items', schema='runner')
    for name, _ in reversed(_COLUMNS):
        op.drop_column('work_items', name, schema='runner')
