"""add captures.sync_id / synced_at — encrypted chat sync over one mailbox

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-31

Every chat entry gets an id that stays the same on every instance it travels
to; that id, not the mail, is what makes the sync idempotent. `synced_at` is
the outbox marker: NULL means "still to send", a timestamp means "already in
the mailbox". Imported entries are stamped on arrival so they are never sent
back to their origin.

Existing entries are given an id and marked as already handled — turning the
sync on must not push the whole previous conversation into the mailbox at once.
"""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.add_column(sa.Column("sync_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("synced_at", sa.DateTime(), nullable=True))
    op.execute(
        "UPDATE captures SET sync_id = lower(hex(randomblob(16))), "
        "synced_at = '1970-01-01 00:00:00.000000' WHERE sync_id IS NULL"
    )
    op.create_index(
        "ix_captures_sync_id",
        "captures",
        ["sync_id"],
        unique=True,
        sqlite_where=sa.text("sync_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_captures_sync_id", table_name="captures")
    with op.batch_alter_table("captures") as batch:
        batch.drop_column("synced_at")
        batch.drop_column("sync_id")
