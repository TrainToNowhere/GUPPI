"""Prompt loading: file-based English prompts + runtime language rule (§5)."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from workplanner.i18n import get_language

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

LANGUAGE_NAMES = {"de": "German", "en": "English"}

WEEKDAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def language_rule() -> str:
    lang = LANGUAGE_NAMES.get(get_language(), "English")
    return (
        f"\nAll user-facing text (titles, notes, reasons, answers) MUST be written in {lang}."
    )


def load(name: str, with_language_rule: bool = True) -> str:
    text = (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8")
    if with_language_rule:
        text += language_rule()
    return text


def format_date(dt: datetime) -> str:
    """Dates given to the model always carry the weekday (lesson learned #3)."""
    return f"{dt.strftime('%Y-%m-%d')} ({WEEKDAYS_EN[dt.weekday()]})"


def upcoming_weekdays(now: datetime | None = None) -> str:
    """Next future date for every weekday name, ordered by proximity.

    Offsets 1..7 cover each weekday exactly once and are all in the future, so
    "Donnerstag" is a lookup instead of date arithmetic — which 8B models get
    wrong (measured: they answered Wed 2026-07-22 for "Thursday" on a Friday).
    """
    now = now or datetime.now()
    days = [now.date() + timedelta(days=offset) for offset in range(1, 8)]
    return ", ".join(f"{WEEKDAYS_EN[day.weekday()]}={day.isoformat()}" for day in days)


def current_date_line(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return (
        f"Current date: {format_date(now)}, time {now.strftime('%H:%M')}.\n"
        f"Next occurrence of each weekday: {upcoming_weekdays(now)}. "
        f"Use these dates directly; never compute a weekday's date yourself."
    )
