"""settings: no model is chosen any more — the colibri server holds one

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-27

The settings page no longer offers a router, standard or quality model (GUPPI
entry 1406): a colibri server holds one model and every local job uses it. A
name still stored there could not be changed any more, and it would break
every call once the server loads another model ("model does not exist"). So
the three are emptied, and empty means the model the server has loaded. The
keys stay for benchmarks that point a copy of the database at one model.
No downgrade: an empty setting already means the loaded model.
"""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE settings SET value = '' "
        "WHERE key IN ('model_router', 'model_standard', 'model_quality')"
    )


def downgrade() -> None:
    pass
