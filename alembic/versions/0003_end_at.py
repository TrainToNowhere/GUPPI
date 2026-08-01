"""add items.end_at — an appointment with a real length

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-01

The column went into the model with the week view (item.end / "offenes Ende")
but never got a migration, so every query against `items` — the model selects
all columns — failed with "no such column: items.end_at" on any database that
was not created from scratch.

"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("end_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.drop_column("end_at")
