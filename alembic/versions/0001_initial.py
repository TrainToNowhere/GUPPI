"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-07-15

"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _enum(*values: str) -> sa.Enum:
    return sa.Enum(*values, native_enum=False)


def upgrade() -> None:
    op.create_table(
        "captures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("mode", _enum("CAPTURE", "ASK", "REVIEW"), nullable=False),
        sa.Column("status", _enum("PENDING", "PROCESSING", "DONE", "FAILED"), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_captures_status", "captures", ["status"])

    op.create_table(
        "items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("type", _enum("TASK", "IDEA", "GOAL", "APPOINTMENT", "NOTE"), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=200), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("priority", _enum("LOW", "MEDIUM", "HIGH"), nullable=True),
        sa.Column("recurrence", sa.String(length=100), nullable=True),
        sa.Column("done", sa.Boolean(), nullable=False),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("snoozed_until", sa.DateTime(), nullable=True),
        sa.Column("source_capture_id", sa.Integer(), sa.ForeignKey("captures.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_items_type", "items", ["type"])
    op.create_index("ix_items_category", "items", ["category"])
    op.create_index("ix_items_due_at", "items", ["due_at"])
    op.create_index("ix_items_archived_at", "items", ["archived_at"])

    op.create_table(
        "item_links",
        sa.Column("a_id", sa.Integer(), sa.ForeignKey("items.id"), primary_key=True),
        sa.Column("b_id", sa.Integer(), sa.ForeignKey("items.id"), primary_key=True),
        sa.Column(
            "relation",
            _enum("RELATED", "SAME_TOPIC", "DEPENDS_ON", "PART_OF"),
            primary_key=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("capture_id", sa.Integer(), sa.ForeignKey("captures.id"), nullable=True),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "inference_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("feature", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("validation_retries", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_inference_log_feature", "inference_log", ["feature"])

    op.create_table(
        "settings",
        sa.Column("key", sa.String(length=100), primary_key=True),
        sa.Column("value", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("settings")
    op.drop_table("inference_log")
    op.drop_table("chat_messages")
    op.drop_table("item_links")
    op.drop_table("items")
    op.drop_table("captures")
