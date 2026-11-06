"""The selection on the overview: a few open entries, and three answers.

Not the resurfacing of old entries (services/resurface.py): that asks about one
entry at a time, weeks old. This is the day's own selection — a handful of open
tasks, ideas and goals — and the three answers that move them on: done, later,
archived.

The selection turns once a day: every day another set of up to ten entries
comes up, so the overview offers something new without the user having to ask
for it. The turn is computed from the clock, not from a counter, so it is the
same set in every window of the app and after a restart.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from sqlalchemy import or_, select

from mindunload.db.engine import session
from mindunload.db.models import Item, ItemType
from mindunload.services import items as items_service

# How often the selection changes: once a day, at midnight.
ROTATION_MINUTES = 24 * 60
# How many entries are shown at once.
DEFAULT_LIMIT = 10
# How long "later" pushes an entry out of the selection.
SNOOZE_DAYS = 7

TYPES = (ItemType.TASK, ItemType.IDEA, ItemType.GOAL)


def candidates(now: datetime | None = None) -> list[Item]:
    """Every entry the selection may show, in a stable order.

    Open, not archived, not pushed away by "later". Dated entries come first
    (the overdue ones at the top), the undated ones last — the same order the
    lists use, so the selection feels like the rest of the app.
    """
    now = now or datetime.now()
    with session() as s:
        rows = list(
            s.scalars(
                select(Item)
                .where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.type.in_(TYPES),
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
                .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
            ).all()
        )
    return rows


def current(now: datetime | None = None, limit: int = DEFAULT_LIMIT) -> list[Item]:
    """The entries of this day — the same ones for the whole day.

    Each entry gets a stable daily rank, so the set does not reshuffle when
    one of its entries is ticked off. The next candidate takes the empty slot;
    the other nine stay exactly where they were.
    """
    now = now or datetime.now()
    rows = candidates(now)
    if not rows:
        return []
    if len(rows) <= limit:
        return rows
    seed = now.toordinal()

    def daily_rank(item: Item) -> bytes:
        return hashlib.blake2b(f"{seed}:{item.id}".encode(), digest_size=8).digest()

    picked = sorted(rows, key=daily_rank)[:limit]
    # Keep the order of the list (dated first) — the day picks, it does not
    # shuffle the visible order.
    order = {item.id: index for index, item in enumerate(rows)}
    return sorted(picked, key=lambda item: order[item.id])


def done(item_id: int) -> None:
    """Ticked off — it leaves the selection and the open lists."""
    items_service.set_done(item_id, True)


def later(item_id: int, now: datetime | None = None) -> None:
    """Later — out of the selection for a while, not lost."""
    now = now or datetime.now()
    items_service.update(item_id, snoozed_until=now + timedelta(days=SNOOZE_DAYS))


def archive(item_id: int) -> None:
    """Archived — gone from every list, still findable in the archive."""
    items_service.archive(item_id)
