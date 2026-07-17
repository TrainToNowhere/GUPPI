"""Recurring items (§7): rule lives on ONE item, due_at is the next occurrence.

Rules: "weekly:N" (every N weeks) and "monthly_weekday" (same nth weekday of
the month, e.g. every 2nd Tuesday). The roller — run at app start and daily —
completes past occurrences (done + done_at, rule removed) and clones exactly
one follow-up item with the next FUTURE occurrence and a fresh reminder.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import Item

WEEKLY_RE = re.compile(r"^weekly:(\d+)$")


def next_occurrence(due: datetime, rule: str, now: datetime | None = None) -> datetime | None:
    """First occurrence strictly after max(due, now). None for unknown rules."""
    now = now or datetime.now()
    threshold = max(due, now)

    match = WEEKLY_RE.match(rule.strip())
    if match:
        step = timedelta(weeks=max(1, int(match.group(1))))
        value = due + step
        while value <= threshold:
            value += step
        return value

    if rule.strip() == "monthly_weekday":
        nth = (due.day - 1) // 7 + 1  # e.g. 2nd Tuesday
        value = due
        while True:
            year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
            value = _nth_weekday(year, month, due.weekday(), nth, due)
            if value > threshold:
                return value

    return None


def _nth_weekday(year: int, month: int, weekday: int, nth: int, template: datetime) -> datetime:
    first = datetime(year, month, 1, template.hour, template.minute)
    offset = (weekday - first.weekday()) % 7
    value = first + timedelta(days=offset + (nth - 1) * 7)
    if value.month != month:  # 5th weekday may not exist; fall back to the last one
        value -= timedelta(days=7)
    return value


def roll(now: datetime | None = None) -> int:
    """Complete past occurrences of recurring items and clone the follow-up.

    Returns the number of rolled items.
    """
    now = now or datetime.now()
    rolled = 0
    with session() as s:
        due_items = list(
            s.scalars(
                select(Item).where(
                    Item.recurrence.is_not(None),
                    Item.due_at.is_not(None),
                    Item.due_at < now,
                    Item.archived_at.is_(None),
                )
            ).all()
        )
        for item in due_items:
            following = next_occurrence(item.due_at, item.recurrence, now)
            rule = item.recurrence
            item.done = True
            item.done_at = item.done_at or item.due_at
            item.recurrence = None
            if following is None:
                continue  # unknown rule: close the occurrence but don't clone blindly
            s.add(
                Item(
                    type=item.type,
                    title=item.title,
                    notes=item.notes,
                    category=item.category,
                    tags=list(item.tags or []),
                    due_at=following,
                    priority=item.priority,
                    recurrence=rule,
                    source_capture_id=item.source_capture_id,
                )
            )
            rolled += 1
    return rolled
