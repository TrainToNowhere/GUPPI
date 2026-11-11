"""entries attached to a chat message as context

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-11

An entry dragged into the chat input travels with the message: the pipeline
reads it, and the bubble shows it as a badge. Stored as id, type and title, so a
badge still names an entry that has been deleted since.
"""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.add_column(sa.Column("context_items", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.drop_column("context_items")
