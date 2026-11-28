"""add captures.sync_items_imported — repair turns imported before item sync

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-01

The first version of the mail sync imported the chat bubble only. A turn that
reports entries therefore had a bubble but nothing in the lists. This flag lets
the next delivery of that mail create the missing entries once and then keeps a
deliberately deleted entry from coming back on every scan.

Existing rows default to false: local captures are never repaired (their own
mail is skipped by instance id), and previously imported turns get their items
on the next scan if the mail is still within the read window.
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.add_column(
            sa.Column(
                "sync_items_imported",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("captures") as batch:
        batch.drop_column("sync_items_imported")
