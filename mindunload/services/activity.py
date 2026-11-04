"""Small, durable log for automatic runs that belong in the Verlauf.

The history was derived from item rows plus ItemEvent; a calendar pull or a mail
sync has no item row of its own. Their summaries are written here as ItemEvent
rows with no item id, so the Today history can show them next to the manual
changes without a second table or migration.
"""

from __future__ import annotations

from datetime import datetime

from mindunload.db.engine import session
from mindunload.db.models import ItemEvent


def record(kind: str, title: str, at: datetime | None = None) -> None:
    with session() as s:
        s.add(ItemEvent(kind=kind, title=title[:500], item_id=None, at=at or datetime.now()))
