"""plan drafts: a draft may ask the cloud; a suggestion may be a shop's whole list

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-09

Task 1639 (the user, 2026-12-09: the drafts were "einfach nicht gut genug"). `plan_drafts.use_cloud`: the user asked
for this one draft to go to the cloud model ("cloud modell in ausnahmen okay"); 0 for every existing row. The wish
itself goes into the `prompt` column that has been there, unused, since 0014. `plan_suggestions.shopping_list`: the
suggestion is the errand to that shop, one step for all its items (its `source_item_id` is one of them); NULL for
every existing row.
"""
from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("plan_drafts") as batch:
        batch.add_column(sa.Column("use_cloud", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("plan_suggestions") as batch:
        batch.add_column(sa.Column("shopping_list", sa.String(length=200), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("plan_suggestions") as batch:
        batch.drop_column("shopping_list")
    with op.batch_alter_table("plan_drafts") as batch:
        batch.drop_column("use_cloud")
