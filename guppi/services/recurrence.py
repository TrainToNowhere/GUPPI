"""Recurring items (§7): rule lives on ONE item, due_at is the next occurrence.

Rules:
  - "daily:N"         every N days
  - "weekly:N"        every N weeks on the same weekday
  - "monthly_date"    the same day-of-month every month (clamped to month length,
                      e.g. the 31st becomes the 28th/30th where it doesn't exist)
  - "monthly_weekday" the same nth weekday of the month, e.g. every 2nd Tuesday

The Android app (MindUnload, data/Recurrence.kt) writes the same family with an
interval: "daily[:n]", "weekly[:n]", "monthly[:n]", "monthly_weekday[:n]",
"yearly[:n]". Series synced or imported from the phone carry it, so it is read
here too ("monthly" is "monthly_date"); what this app writes is unchanged (E111).

The roller — run at app start and daily — completes past occurrences (done +
done_at, rule removed) and clones exactly one follow-up item with the next
FUTURE occurrence and a fresh reminder.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item

# kind[:interval] — both dialects (see the module docstring).
RULE_RE = re.compile(r"^(daily|weekly|monthly|monthly_date|monthly_weekday|yearly)(?::(\d+))?$")

# The calendar shows recurring series one year ahead. The window moves with the
# clock: a series that has run for a year is immediately visible for the next
# one, without materializing fifty-two database rows per series.
HORIZON_DAYS = 365
MAX_OCCURRENCES = 500


@dataclass(frozen=True)
class Occurrence:
    """One virtual occurrence of a recurring item; the row stays the series."""

    item: Item
    due_at: datetime
    end_at: datetime | None


def _exception_key(value: datetime) -> str:
    return value.isoformat(timespec="minutes")


def is_exception(item: Item, due_at: datetime | None = None) -> bool:
    value = due_at or item.due_at
    return bool(value and _exception_key(value) in set(item.recurrence_exceptions or []))


def _with_exception(item: Item, occurrence_at: datetime, present: bool) -> None:
    values = set(item.recurrence_exceptions or [])
    key = _exception_key(occurrence_at)
    if present:
        values.add(key)
    else:
        values.discard(key)
    # SQLAlchemy does not detect an in-place mutation of a plain JSON list.
    item.recurrence_exceptions = sorted(values)


def _require_occurrence(item: Item, occurrence_at: datetime) -> None:
    if not item.recurrence or item.due_at is None:
        raise ValueError("item is not a recurring series")
    if _exception_key(occurrence_at) in set(item.recurrence_exceptions or []):
        raise ValueError("occurrence is already an exception")
    # Asking about one exact slot also validates dates outside the display's
    # rolling year; the horizon is moved back purely for this membership test.
    found = occurrences_between(
        item,
        occurrence_at,
        occurrence_at,
        now=occurrence_at - timedelta(days=HORIZON_DAYS),
    )
    if not found:
        raise ValueError("occurrence does not belong to this series")


def skip_occurrence(series_id: int, occurrence_at: datetime) -> Item | None:
    """Skip exactly one occurrence, leaving every other repetition intact."""
    with session() as s:
        item = s.get(Item, series_id)
        if item is None:
            return None
        _require_occurrence(item, occurrence_at)
        _with_exception(item, occurrence_at, True)
        s.flush()
        return item


def restore_occurrence(series_id: int, occurrence_at: datetime) -> Item | None:
    """Undo a single-occurrence deletion."""
    with session() as s:
        item = s.get(Item, series_id)
        if item is None:
            return None
        _with_exception(item, occurrence_at, False)
        s.flush()
        return item


def split_occurrence(series_id: int, occurrence_at: datetime, **fields) -> Item | None:
    """Detach one occurrence as a normal appointment and skip its series slot.

    Both writes share one transaction: there can never be a visible duplicate
    (detached row without exception) nor a lost appointment (exception without
    its detached row).
    """
    with session() as s:
        series = s.get(Item, series_id)
        if series is None:
            return None
        _require_occurrence(series, occurrence_at)
        duration = (series.end_at - series.due_at) if series.end_at else None
        detached = Item(
            type=series.type,
            title=series.title,
            notes=series.notes,
            category=series.category,
            tags=list(series.tags or []),
            due_at=occurrence_at,
            end_at=(occurrence_at + duration) if duration else None,
            priority=series.priority,
            recurrence=None,
            all_day=series.all_day,
            source_capture_id=series.source_capture_id,
        )
        for key, value in fields.items():
            if key not in {"id", "recurrence", "recurrence_exceptions"} and hasattr(detached, key):
                setattr(detached, key, value)
        _with_exception(series, occurrence_at, True)
        s.add(detached)
        s.flush()
        return detached


def occurrences_between(
    item: Item,
    start: datetime,
    end: datetime,
    now: datetime | None = None,
    horizon_days: int = HORIZON_DAYS,
) -> list[Occurrence]:
    """The series' occurrences in [start, end], capped to a rolling year.

    Nothing is written: the item row remains the series and the calendar gets
    one virtual occurrence per matching slot. A year from *now* is the furthest
    the projection goes, so the window rolls forward as time passes.
    """
    if item.due_at is None or not item.recurrence:
        return []
    now = now or datetime.now()
    horizon_end = now + timedelta(days=horizon_days)
    limit_end = min(end, horizon_end)
    if start > limit_end:
        return []

    current = item.due_at
    if current < start:
        # First occurrence at or after start. The tiny step back makes an
        # occurrence exactly on `start` count instead of being skipped.
        current = next_occurrence(
            current, item.recurrence, start - timedelta(microseconds=1)
        )
    if current is None or current > limit_end:
        return []

    duration = (item.end_at - item.due_at) if item.end_at else None
    exceptions = set(item.recurrence_exceptions or [])
    found: list[Occurrence] = []
    while current is not None and current <= limit_end and len(found) < MAX_OCCURRENCES:
        if _exception_key(current) not in exceptions:
            found.append(
                Occurrence(
                    item=item,
                    due_at=current,
                    end_at=(current + duration) if duration else None,
                )
            )
        following = next_occurrence(current, item.recurrence, current)
        if following is None or following <= current:
            break
        current = following
    return found


_RRULE_KINDS = {"DAILY": "daily", "WEEKLY": "weekly", "MONTHLY": "monthly", "YEARLY": "yearly"}


def normalize_rule(rule: str | None) -> str | None:
    """A rule as written by a person or another agent, in the app's own words.

    The app's and the phone's rules stand as they are. A plain iCalendar RRULE
    — what the MCP description once asked for, "FREQ=WEEKLY" was stored raw and
    never repeated (E115) — is translated: FREQ with INTERVAL, and a monthly
    BYDAY with an ordinal ("2TU") as the same weekday of the month. What the
    app cannot repeat (several weekdays, an end by COUNT/UNTIL, hours) raises
    ValueError with the reason, so the writer can say it differently.
    """
    text = (rule or "").strip()
    if not text:
        return None
    if RULE_RE.match(text.lower()):
        return text.lower()
    body = text[6:] if text.upper().startswith("RRULE:") else text
    parts = dict(part.split("=", 1) for part in body.upper().split(";") if "=" in part)
    kind = _RRULE_KINDS.get(parts.get("FREQ", ""))
    if kind is None or not parts:
        raise ValueError(
            f"recurrence {text!r} is no rule this app repeats: use daily:N, weekly:N, monthly_date, "
            "monthly_weekday, yearly, or an RRULE with FREQ=DAILY/WEEKLY/MONTHLY/YEARLY"
        )
    for unsupported in ("COUNT", "UNTIL", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "BYHOUR", "BYMINUTE"):
        if unsupported in parts:
            raise ValueError(f"recurrence {text!r}: {unsupported} cannot be repeated by this app")
    interval = parts.get("INTERVAL", "1")
    if not interval.isdigit() or int(interval) < 1:
        raise ValueError(f"recurrence {text!r}: INTERVAL must be a positive number")
    step = int(interval)
    byday = [day for day in parts.get("BYDAY", "").split(",") if day]
    if len(byday) > 1:
        raise ValueError(f"recurrence {text!r}: BYDAY with several days cannot be repeated by this app "
                         "(one entry per weekday instead)")
    if kind == "monthly" and byday and byday[0][:-2]:
        kind = "monthly_weekday"  # "2TU": the due date already says which Tuesday
    if kind == "monthly" and step == 1:
        return "monthly_date"
    return f"{kind}:{step}" if step > 1 or kind in ("daily", "weekly") else kind


def next_occurrence(due: datetime, rule: str, now: datetime | None = None) -> datetime | None:
    """First occurrence strictly after max(due, now). None for unknown rules."""
    now = now or datetime.now()
    threshold = max(due, now)
    match = RULE_RE.match((rule or "").strip().lower())
    if not match:
        return None
    kind, step = match.group(1), max(1, int(match.group(2) or 1))

    if kind == "daily":
        return _step_past(due, timedelta(days=step), threshold)
    if kind == "weekly":
        return _step_past(due, timedelta(weeks=step), threshold)
    if kind in ("monthly", "monthly_date", "yearly"):
        months = step * 12 if kind == "yearly" else step
        value = due
        while True:
            for _ in range(months):
                value = _add_month(value, due.day)
            if value > threshold:
                return value
    # monthly_weekday
    nth = (due.day - 1) // 7 + 1  # e.g. 2nd Tuesday
    value = due
    while True:
        for _ in range(step):
            year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
            value = value.replace(year=year, month=month, day=1)
        value = _nth_weekday(value.year, value.month, due.weekday(), nth, due)
        if value > threshold:
            return value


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
                    recurrence_exceptions=list(item.recurrence_exceptions or []),
                    all_day=item.all_day,
                    source_capture_id=item.source_capture_id,
                    # A plan step stays in its plan, and its bar keeps its
                    # length: the start moves by as much as the due date.
                    parent_id=item.parent_id,
                    start_at=(item.start_at + (following - item.due_at)) if item.start_at else None,
                    is_milestone=item.is_milestone,
                )
            )
            rolled += 1
    return rolled
