"""inference_log: the two phases of an answer — reading the prompt, writing the answer

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-25

prompt_ms and generation_ms give the statistics prompt processing (pp/s) and
token generation (tg/s) apart from the whole time. Ollama reports both per
answer; colibri's are timed from its stream. NULL means not measured:
OpenRouter, and every row written before this migration.
"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("inference_log") as batch:
        batch.add_column(sa.Column("prompt_ms", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("generation_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("inference_log") as batch:
        batch.drop_column("generation_ms")
        batch.drop_column("prompt_ms")
