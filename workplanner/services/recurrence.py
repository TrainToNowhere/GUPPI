"""Recurring items (§7): rule lives on ONE item, due_at is the next occurrence.

Rules:
  - "daily:N"         every N days
  - "weekly:N"        every N weeks on the same weekday
  - "monthly_date"    the same day-of-month every month (clamped to month length,
                      e.g. the 31st becomes the 28th/30th where it doesn't exist)
  - "monthly_weekday" the same nth weekday of the month, e.g. every 2nd Tuesday

The roller — run at app start and daily — completes past occurrences (done +
done_at, rule removed) and clones exactly one follow-up item with the next
FUTURE occurrence and a fresh reminder.
"""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import Item

DAILY_RE = re.compile(r"^daily:(\d+)$")
WEEKLY_RE = re.compile(r"^weekly:(\d+)$")


def next_occurrence(due: datetime, rule: str, now: datetime | None = None) -> datetime | None:
    """First occurrence strictly after max(due, now). None for unknown rules."""
    now = now or datetime.now()
    threshold = max(due, now)
    rule = rule.strip()

    daily = DAILY_RE.match(rule)
    if daily:
        return _step_past(due, timedelta(days=max(1, int(daily.group(1)))), threshold)

    weekly = WEEKLY_RE.match(rule)
    if weekly:
        return _step_past(due, timedelta(weeks=max(1, int(weekly.group(1)))), threshold)

    if rule == "monthly_date":
        value = due
        while True:
            value = _add_month(value, due.day)
            if value > threshold:
                return value

    if rule == "monthly_weekday":
        nth = (due.day - 1) // 7 + 1  # e.g. 2nd Tuesday
        value = due
        while True:
            year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
            value = _nth_weekday(year, month, due.weekday(), nth, due)
            if value > threshold:
                return value

    return None


def _step_past(due: datetime, step: timedelta, threshold: datetime) -> datetime:
    """First multiple of `step` strictly after `threshold`, aligned to `due`."""
    value = due + step
    while value <= threshold:
        value += step
    return value


def _add_month(value: datetime, target_day: int) -> datetime:
    """One calendar month after `value`, on `target_day` clamped to month length."""
    year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
    day = min(target_day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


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
            # A recurring appointment keeps its length: the end moves with the
            # start rather than staying on the occurrence that just closed.
            duration = (item.end_at - item.due_at) if item.end_at else None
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
                    end_at=(following + duration) if duration else None,
                    priority=item.priority,
                    recurrence=rule,
                    source_capture_id=item.source_capture_id,
                )
            )
            rolled += 1
    return rolled
