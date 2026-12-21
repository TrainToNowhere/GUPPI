"""settings: the one calendar subscription becomes a list

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-09

The user, 2026-12-09: any number of calendars, not one. `ics_url` and `ics_category` become the first entry of
`ics_subscriptions` (a JSON list, services/ics_sync.py) with the id "1", and the appointments that calendar already
brought get that id in front of their external id ("1/uid@occurrence"), so the next pull updates them instead of
pulling them a second time. Without an address there is nothing to carry over; the two rows go either way.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def _setting(bind, key: str) -> str:
    return (bind.execute(sa.text("SELECT value FROM settings WHERE key = :k"), {"k": key}).scalar() or "").strip()


def upgrade() -> None:
    bind = op.get_bind()
    url, category = _setting(bind, "ics_url"), _setting(bind, "ics_category")
    if url:
        value = json.dumps([{"id": "1", "url": url, "category": category}])
        bind.execute(sa.text("DELETE FROM settings WHERE key = 'ics_subscriptions'"))
        bind.execute(sa.text("INSERT INTO settings (key, value) VALUES ('ics_subscriptions', :v)"), {"v": value})
        bind.execute(sa.text(
            "UPDATE items SET external_id = '1/' || external_id WHERE external_source = 'ics' AND external_id IS NOT NULL"
        ))
    bind.execute(sa.text("DELETE FROM settings WHERE key IN ('ics_url', 'ics_category')"))


def downgrade() -> None:
    """Back to one subscription: the first of the list; the others' appointments stay as they are."""
    bind = op.get_bind()
    try:
        rows = json.loads(_setting(bind, "ics_subscriptions") or "[]")
    except ValueError:
        rows = []
    if rows:
        first = rows[0]
        for key, value in (("ics_url", first.get("url") or ""), ("ics_category", first.get("category") or "")):
            bind.execute(sa.text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": key, "v": value})
        prefix = f"{first.get('id')}/"
        bind.execute(
            sa.text(
                "UPDATE items SET external_id = substr(external_id, :n) "
                "WHERE external_source = 'ics' AND external_id LIKE :p"
            ),
            {"n": len(prefix) + 1, "p": prefix + "%"},
        )
    bind.execute(sa.text("DELETE FROM settings WHERE key = 'ics_subscriptions'"))
