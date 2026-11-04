"""Recurring series are projected into the calendar without multiplying rows."""

from __future__ import annotations

from datetime import datetime, timedelta

from mindunload.db.models import ItemType
from mindunload.services import items as items_service
from mindunload.services import recurrence

NOW = datetime(2026, 11, 2, 13, 0)  # a Monday, after 06:00


def _series(rule: str = "weekly:1", due: datetime = datetime(2026, 11, 9, 6, 0)):
    return items_service.create(
        ItemType.APPOINTMENT,
        "Outlook-Termin-Management",
        due_at=due,
        end_at=due + timedelta(minutes=30),
        recurrence=rule,
    )


def test_a_weekly_series_is_projected_for_every_week():
    item = _series()

    found = recurrence.occurrences_between(
        item, datetime(2026, 11, 9), datetime(2026, 12, 7, 23, 59), now=NOW
    )

    assert [entry.due_at for entry in found] == [
        datetime(2026, 11, 9, 6, 0),
        datetime(2026, 11, 16, 6, 0),
        datetime(2026, 11, 23, 6, 0),
        datetime(2026, 11, 30, 6, 0),
        datetime(2026, 12, 7, 6, 0),
    ]
    assert all(entry.end_at == entry.due_at + timedelta(minutes=30) for entry in found)
    assert all(entry.item.id == item.id for entry in found)


def test_the_projection_stops_one_year_ahead_and_rolls_with_now():
    item = _series()

    within = recurrence.occurrences_between(
        item, datetime(2027, 10, 1), datetime(2027, 10, 31), now=NOW
    )
    beyond = recurrence.occurrences_between(
        item, datetime(2027, 12, 1), datetime(2027, 12, 31), now=NOW
    )

    assert within  # still inside the rolling 365-day window
    assert beyond == []  # beyond it; a later `now` moves the window on


def test_a_start_after_the_base_finds_the_first_occurrence_at_or_after_it():
    item = _series()

    found = recurrence.occurrences_between(
        item, datetime(2026, 11, 16, 6, 0), datetime(2026, 11, 16, 23, 0), now=NOW
    )

    assert [entry.due_at for entry in found] == [datetime(2026, 11, 16, 6, 0)]
