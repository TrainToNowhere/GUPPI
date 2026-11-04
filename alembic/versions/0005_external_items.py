"""add items.external_source / external_id / all_day — imported calendar entries

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-29

An appointment that came from an external calendar has to be recognisable
again on the next pull: `(external_source, external_id)` is that identity, and
the unique index is what turns a sync into an update instead of a second copy
in the week. Locally created entries leave both NULL — the index therefore only
covers rows that have an external identity, so any number of local entries can
coexist with it.

`all_day` exists because an all-day appointment has no time of day: stored as
00:00 it would be drawn as a one-hour block at midnight.

"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("external_source", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("external_id", sa.String(length=255), nullable=True))
        batch.add_column(
            sa.Column("all_day", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    op.create_index("ix_items_external_source", "items", ["external_source"])
    op.create_index("ix_items_external_id", "items", ["external_id"])
    op.create_index(
        "ix_items_external",
        "items",
        ["external_source", "external_id"],
        unique=True,
        sqlite_where=sa.text("external_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_items_external", table_name="items")
    op.drop_index("ix_items_external_id", table_name="items")
    op.drop_index("ix_items_external_source", table_name="items")
    with op.batch_alter_table("items") as batch:
        batch.drop_column("all_day")
        batch.drop_column("external_id")
        batch.drop_column("external_source")
