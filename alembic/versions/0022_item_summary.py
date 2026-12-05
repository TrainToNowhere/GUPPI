"""items: a short summary of a long note, written in the background

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-03

The user's choice (2026-12-03): long notes get a summary of at most two sentences, at most four an hour, shown in
the chat's found entries, the entry's head and the search (services/summaries.py). `summary_hash` keeps which
title and notes it was written from, `summary_at` when. NULL for every row: the background fills them.
"""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("summary", sa.Text(), nullable=True))
        batch.add_column(sa.Column("summary_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("summary_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.drop_column("summary_at")
        batch.drop_column("summary_hash")
        batch.drop_column("summary")
