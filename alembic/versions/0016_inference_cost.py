"""inference_log: the exact cost OpenRouter charged per call

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-19

cost_usd is what OpenRouter reports in the response (usage.cost, 1 credit =
1 USD). NULL means unknown: local models, and every row written before this
migration. It is never estimated.
"""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("inference_log") as batch:
        batch.add_column(sa.Column("cost_usd", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("inference_log") as batch:
        batch.drop_column("cost_usd")
