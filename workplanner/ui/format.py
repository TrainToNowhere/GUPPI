"""Small display helpers shared by views."""

from __future__ import annotations

from datetime import datetime

from workplanner.i18n import t

WEEKDAYS = {"de": ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"], "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}


def format_due(due: datetime | None, lang: str) -> str:
    if due is None:
        return ""
    wd = WEEKDAYS.get(lang, WEEKDAYS["en"])[due.weekday()]
    if (due.hour, due.minute) == (0, 0):
        return f"{wd} {due.strftime('%d.%m.%Y')}"
    return f"{wd} {due.strftime('%d.%m.%Y %H:%M')}"


def due_label(due: datetime | None, lang: str, now: datetime | None = None) -> str:
    if due is None:
        return ""
    text = format_due(due, lang)
    now = now or datetime.now()
    if due < now:
        text += f" · {t('overdue')}"
    return text
