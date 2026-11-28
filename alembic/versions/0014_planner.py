"""planner: plan trees on items, suggestions and drafts

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-13

A plan is a GOAL with a plan kind; its steps hang below it through parent_id
and carry a start next to their due date. What the model proposes waits in
plan_suggestions until it is accepted, and each request to the model is a row
in plan_drafts. Existing entries belong to no plan.
"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.add_column(sa.Column("parent_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("start_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("plan_kind", sa.String(length=20), nullable=True))
        batch.add_column(
            sa.Column("is_milestone", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.create_foreign_key(
            "fk_items_parent_id", "items", ["parent_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_index("ix_items_parent_id", ["parent_id"])

    op.create_table(
        "plan_suggestions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "parent_suggestion_id",
            sa.Integer(),
            sa.ForeignKey("plan_suggestions.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "accepted_item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("start_at", sa.DateTime(), nullable=True),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("is_milestone", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("priority", sa.String(length=20), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_plan_suggestions_plan_id", "plan_suggestions", ["plan_id"])

    op.create_table(
        "plan_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_plan_drafts_plan_id", "plan_drafts", ["plan_id"])
    op.create_index("ix_plan_drafts_status", "plan_drafts", ["status"])


def downgrade() -> None:
    op.drop_index("ix_plan_drafts_status", table_name="plan_drafts")
    op.drop_index("ix_plan_drafts_plan_id", table_name="plan_drafts")
    op.drop_table("plan_drafts")
    op.drop_index("ix_plan_suggestions_plan_id", table_name="plan_suggestions")
    op.drop_table("plan_suggestions")
    with op.batch_alter_table("items") as batch:
        batch.drop_index("ix_items_parent_id")
        batch.drop_constraint("fk_items_parent_id", type_="foreignkey")
        batch.drop_column("is_milestone")
        batch.drop_column("plan_kind")
        batch.drop_column("start_at")
        batch.drop_column("parent_id")
