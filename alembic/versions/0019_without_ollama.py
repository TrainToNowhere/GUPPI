"""settings: Ollama is gone — its address and its model names go with it

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-26

The local engine is colibri alone (journal E101). A model setting that is not a
colibri name ("colibri/<id>") names an Ollama model nobody serves any more; it
is emptied, and an empty model setting means the model the colibri server has
loaded. The Ollama address is dropped. Settings already on colibri stay as they
are. No downgrade: the Ollama names are not worth restoring without Ollama.
"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE settings SET value = '' "
        "WHERE key IN ('model_router', 'model_standard', 'model_quality') "
        "AND value != '' AND value NOT LIKE 'colibri/%'"
    )
    op.execute("DELETE FROM settings WHERE key = 'ollama_base_url'")


def downgrade() -> None:
    pass
