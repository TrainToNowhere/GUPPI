"""add captures.audio_path / audio_seconds — a capture that was recorded

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-03

Meeting recordings keep their audio file: the recording is what was said, the
transcript only what a model heard, so the chat can play the original back.
The mode column needs no change — the enums are stored as plain strings
without a CHECK constraint, so MEETING fits the existing column.

"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.add_column(sa.Column("audio_path", sa.String(length=1000), nullable=True))
        batch.add_column(sa.Column("audio_seconds", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.drop_column("audio_seconds")
        batch.drop_column("audio_path")
