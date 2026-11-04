"""add recurrence exceptions to items

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-02

A single occurrence can be detached from or skipped in a series without
changing the other occurrences. The ISO start times live on the series itself,
so export and mail sync carry them with the appointment.
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("recurrence_exceptions", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.drop_column("recurrence_exceptions")
