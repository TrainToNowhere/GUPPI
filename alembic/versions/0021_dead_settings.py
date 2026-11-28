"""settings: drop the rows no code reads any more

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-27

Left behind by features that are gone: the morning briefing (briefing_time,
briefing_last_date — removed in 29e46cf), the cleanup tab (cleanup_last_date),
Ollama's context window (num_ctx, E101) and the old voice switch and hotkey
(voice_enabled, voice_hotkey). Nothing reads them; they only sat in the table.
No downgrade: their values steered nothing that still exists.
"""
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

DEAD = ("briefing_time", "briefing_last_date", "cleanup_last_date", "num_ctx", "voice_enabled", "voice_hotkey")


def upgrade() -> None:
    keys = ", ".join(f"'{key}'" for key in DEAD)
    op.execute(f"DELETE FROM settings WHERE key IN ({keys})")


def downgrade() -> None:
    pass
