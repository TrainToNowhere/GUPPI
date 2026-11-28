"""planner: suggestions point at existing entries

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-13

A suggestion now always names an existing entry (source_item_id); accepting it
attaches that entry to the plan. Free-text suggestions of the old kind cannot
carry a source, so the table is emptied. A draft needs no request text any
more, so plan_drafts.prompt becomes nullable.
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM plan_suggestions")
    with op.batch_alter_table("plan_suggestions") as batch:
        batch.add_column(sa.Column("source_item_id", sa.Integer(), nullable=False))
        batch.create_foreign_key(
            "fk_plan_suggestions_source_item_id", "items", ["source_item_id"], ["id"], ondelete="CASCADE"
        )
        batch.create_index("ix_plan_suggestions_source_item_id", ["source_item_id"])
    with op.batch_alter_table("plan_drafts") as batch:
        batch.alter_column("prompt", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE plan_drafts SET prompt = '' WHERE prompt IS NULL")
    with op.batch_alter_table("plan_drafts") as batch:
        batch.alter_column("prompt", existing_type=sa.Text(), nullable=False)
    with op.batch_alter_table("plan_suggestions") as batch:
        batch.drop_index("ix_plan_suggestions_source_item_id")
        batch.drop_constraint("fk_plan_suggestions_source_item_id", type_="foreignkey")
        batch.drop_column("source_item_id")
