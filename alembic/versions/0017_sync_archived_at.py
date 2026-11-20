"""items: when a calendar or Jira sync archived an entry itself

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-19

An entry the sync archived (closed in Jira, cancelled in the calendar) must come
back when it reappears there; an entry the user archived must stay hidden. The
sync writes the same timestamp to archived_at and sync_archived_at, so a later
archive by the user (a new archived_at) makes the two differ by itself. NULL for
every row written before this migration: those stay archived.
"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("sync_archived_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.drop_column("sync_archived_at")
