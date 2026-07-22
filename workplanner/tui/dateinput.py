"""Parsing due dates typed as text.

The GUI opens a DatePicker; a terminal has no such thing, so the dialog takes a
typed date. Accepted (time optional everywhere, 24 h):

    31.12.2026 14:30   31.12.26   31.12.   2026-12-31 14:30
    heute / today      morgen / tomorrow      +3  (in three days)

Everything is parsed against a caller-supplied "now" so the tests do not depend
on the wall clock.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from workplanner.i18n import t

RELATIVE_TODAY = {"heute", "today"}
RELATIVE_TOMORROW = {"morgen", "tomorrow"}

_TIME = re.compile(r"^(\d{1,2})[:.](\d{2})$")
_OFFSET = re.compile(r"^\+(\d+)$")


class DueFormatError(ValueError):
    """The text is not a date this parser understands."""

    def __init__(self) -> None:
        super().__init__(t("item.due.invalid"))


def _parse_date(token: str, today: date) -> date:
    if token in RELATIVE_TODAY:
        return today
    if token in RELATIVE_TOMORROW:
        return today + timedelta(days=1)

    offset = _OFFSET.match(token)
    if offset:
        return today + timedelta(days=int(offset.group(1)))

    # ISO first — unambiguous, and what an export writes back.
    try:
        return date.fromisoformat(token)
    except ValueError:
        pass

    parts = [p for p in token.split(".") if p]
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise DueFormatError()
    day, month = int(parts[0]), int(parts[1])
    if len(parts) == 2:
        year = today.year
    else:
        year = int(parts[2])
        if year < 100:  # "31.12.26"
            year += 2000
    try:
        return date(year, month, day)
    except ValueError as error:
        raise DueFormatError() from error


def _parse_time(token: str) -> time:
    match = _TIME.match(token)
    if not match:
        raise DueFormatError()
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        raise DueFormatError()
    return time(hour, minute)


def parse_due(text: str, now: datetime | None = None) -> datetime | None:
    """Empty text means "no due date"; anything unparseable raises DueFormatError."""
    text = (text or "").strip().lower()
    if not text:
        return None
    now = now or datetime.now()

    tokens = text.split()
    if len(tokens) > 2:
        raise DueFormatError()
    day = _parse_date(tokens[0], now.date())
    clock = _parse_time(tokens[1]) if len(tokens) == 2 else time(0, 0)
    return datetime.combine(day, clock)


def format_due_input(value: datetime | None) -> str:
    """Render a due date back into something parse_due() accepts."""
    if value is None:
        return ""
    if (value.hour, value.minute) == (0, 0):
        return value.strftime("%d.%m.%Y")
    return value.strftime("%d.%m.%Y %H:%M")
