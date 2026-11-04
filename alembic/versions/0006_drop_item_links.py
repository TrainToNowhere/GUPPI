"""drop item_links — entries are found by category and tag now

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-30

Linking two entries was a feature of the parse prompt: the model decided which
of the entries it had just read belonged together. In practice that was a
relation nobody asked for and nobody read — the item dialog was the only place
it showed, and there the same information was already available as "which other
entries carry this category or this tag".

So the table goes, with its data. Nothing points at it: `item_links` referenced
`items` and nothing referenced `item_links`, so no other row is affected.
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("item_links")


def downgrade() -> None:
    """Recreating the empty table is enough: the rows are gone for good, and a
    backup of the database is what restores them, not a downgrade."""
    import sqlalchemy as sa

    op.create_table(
        "item_links",
        sa.Column("a_id", sa.Integer(), sa.ForeignKey("items.id"), primary_key=True),
        sa.Column("b_id", sa.Integer(), sa.ForeignKey("items.id"), primary_key=True),
        sa.Column("relation", sa.String(length=20), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
