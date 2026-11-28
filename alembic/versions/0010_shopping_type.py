"""widen items.type for SHOPPING_ITEM

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-02

The initial table was created from the five item types of that time, so SQLAlchemy
picked ``VARCHAR(11)`` — the length of ``APPOINTMENT``. ``SHOPPING_ITEM`` is two
characters longer. SQLite ignores the length, but the schema should say what the
model says; a later autogenerate would otherwise keep proposing this diff.
"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.alter_column(
            "type",
            type_=sa.String(length=20),
            existing_type=sa.String(length=11),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("items") as batch:
        batch.alter_column(
            "type",
            type_=sa.String(length=11),
            existing_type=sa.String(length=20),
            existing_nullable=False,
        )
