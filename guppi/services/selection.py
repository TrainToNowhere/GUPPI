"""The reminders on the overview: a few open entries, and three answers.

Two sources, one list. First the entries that have been sitting undated and
undone for weeks (services/resurface.py) — they ask "still relevant?". Then the
day's own pick: a handful of open tasks, ideas and goals, so the overview
offers something new without the user having to ask for it. Three answers move
them on: done, later, archived.

The pick turns once a day, computed from the clock, not from a counter, so it
is the same set in every tab and after a restart.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from sqlalchemy import or_, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import items as items_service
from guppi.services import resurface

# How often the selection changes: once a day, at midnight.
ROTATION_MINUTES = 24 * 60
# How many entries are shown at once.
DEFAULT_LIMIT = 10
# How long "later" pushes an entry out of the selection.
SNOOZE_DAYS = 7
# How old an entry must be before the overview says it lies around (the user,
# 2026-12-02: "alles anzeigen, das älter als 7 tage ist") — this morning's
# entries are new, not lying around.
OVERVIEW_MIN_AGE_DAYS = 7

TYPES = (ItemType.TASK, ItemType.IDEA, ItemType.GOAL)


def candidates(now: datetime | None = None, min_age_days: int = 0) -> list[Item]:
    """Every entry the selection may show, in a stable order.

    Open, not archived, not pushed away by "later". Dated entries come first
    (the overdue ones at the top), the undated ones last — the same order the
    lists use, so the selection feels like the rest of the app.
    """
    now = now or datetime.now()
    young = [Item.created_at <= now - timedelta(days=min_age_days)] if min_age_days else []
    with session() as s:
        rows = list(
            s.scalars(
                select(Item)
                .where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.type.in_(TYPES),
                    Item.plan_kind.is_(None),
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                    *young,
                )
                .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
            ).all()
        )
    return rows


def current_with_age(
    now: datetime | None = None, limit: int | None = DEFAULT_LIMIT, min_age_days: int = 0
) -> list[tuple[Item, int | None]]:
    """The reminders of this day, each with the weeks it has been open — or
    None for an entry of the daily pick, which has no age to show.

    Old undated entries come first, then the pick. Each picked entry gets a
    stable daily rank, so the set does not reshuffle when one of its entries
    is ticked off. The next candidate takes the empty slot; the others stay
    exactly where they were. Without a limit every candidate is shown.
    """
    now = now or datetime.now()
    old = resurface.due(now, limit=limit)
    aged = [(item, open_weeks(item, now)) for item in old]
    taken = {item.id for item in old}
    rows = [item for item in candidates(now, min_age_days) if item.id not in taken]
    if not rows:
        return aged
    if limit is None:
        return aged + [(item, None) for item in rows]
    room = limit - len(old)
    if room <= 0:
        return aged
    if len(rows) > room:
        seed = now.toordinal()

        def daily_rank(item: Item) -> bytes:
            return hashlib.blake2b(f"{seed}:{item.id}".encode(), digest_size=8).digest()

        picked = {item.id for item in sorted(rows, key=daily_rank)[:room]}
        # Keep the order of the list (dated first) — the day picks, it does
        # not shuffle the visible order.
        rows = [item for item in rows if item.id in picked]
    return aged + [(item, None) for item in rows]


def current(now: datetime | None = None, limit: int | None = DEFAULT_LIMIT) -> list[Item]:
    """The reminders of this day: old undated entries first, then the pick."""
    return [item for item, _weeks in current_with_age(now, limit)]


def open_weeks(item: Item, now: datetime | None = None) -> int:
    """Whole weeks an entry has been open — shown next to an old entry."""
    now = now or datetime.now()
    return max(0, (now - item.created_at).days // 7)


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
