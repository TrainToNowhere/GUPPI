"""add items.sync_id / sync_hash and item_events — sync changes, not just chat

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-01

An entry now has an identity of its own across instances, so a completed or
renamed entry can find the same row on the other device. `sync_hash` is the
local fingerprint of the last state that was sent; when it differs, the sync
sends an update mail.

`item_events` gives the Verlauf a line for changes that leave the item rows
without a trace (history otherwise reads created_at / done_at).
"""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("sync_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("sync_hash", sa.String(length=64), nullable=True))
    op.execute(
        "UPDATE items SET sync_id = lower(hex(randomblob(16))) WHERE sync_id IS NULL"
    )
    op.create_index(
        "ix_items_sync_id",
        "items",
        ["sync_id"],
        unique=True,
        sqlite_where=sa.text("sync_id IS NOT NULL"),
    )
    op.create_table(
        "item_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=True),
    )
    op.create_index("ix_item_events_at", "item_events", ["at"])


def downgrade() -> None:
    op.drop_index("ix_item_events_at", table_name="item_events")
    op.drop_table("item_events")
    op.drop_index("ix_items_sync_id", table_name="items")
    with op.batch_alter_table("items") as batch:
        batch.drop_column("sync_hash")
        batch.drop_column("sync_id")
