"""Recurring series are projected into the calendar without multiplying rows."""

from __future__ import annotations

from datetime import datetime, timedelta

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import recurrence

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


# --- the Android app's dialect (MindUnload Recurrence.kt; E111) ---------------
# "daily[:n]", "weekly[:n]", "monthly[:n]", "monthly_weekday[:n]", "yearly[:n]" — n is
# the interval. Series synced from the phone carry it: "monthly_weekday:3" (first Monday
# every three months) came 2026-11-02 and the desktop showed only its first date.

import pytest  # noqa: E402

from guppi.services.recurrence import next_occurrence  # noqa: E402

D = datetime(2027, 1, 4, 9, 0)  # the first Monday of January


@pytest.mark.parametrize(
    "rule, expected",
    [
        ("monthly_weekday:3", datetime(2027, 4, 5, 9, 0)),  # first Monday, three months on
        ("monthly_weekday", datetime(2027, 2, 1, 9, 0)),
        ("monthly:2", datetime(2027, 3, 4, 9, 0)),
        ("monthly", datetime(2027, 2, 4, 9, 0)),
        ("yearly", datetime(2028, 1, 4, 9, 0)),
        ("daily", datetime(2027, 1, 5, 9, 0)),
        ("weekly", datetime(2027, 1, 11, 9, 0)),
        ("weekly:2", datetime(2027, 1, 18, 9, 0)),
        ("monthly_date", datetime(2027, 2, 4, 9, 0)),
    ],
)
def test_the_phone_s_rules_repeat_on_the_desktop_too(rule, expected):
    assert next_occurrence(D, rule, now=D) == expected


def test_yearly_on_the_29th_of_february_falls_back_like_the_phone():
    assert next_occurrence(datetime(2028, 2, 29, 9), "yearly", now=datetime(2028, 2, 29, 9)) == datetime(2029, 2, 28, 9)


def test_an_unknown_rule_still_repeats_nothing():
    assert next_occurrence(D, "fortnightly", now=D) is None


# --- rules written by other agents (MCP) as RRULE (E115) ------------------------
# The MCP tool description asked for "RRULE, e.g. FREQ=WEEKLY" — which the app stored as
# it was and never repeated. Written through the API, a plain RRULE is translated; what
# cannot be said in the app's rules is refused with a reason.

from guppi.services.recurrence import normalize_rule  # noqa: E402


@pytest.mark.parametrize(
    "written, stored",
    [
        ("weekly:2", "weekly:2"),
        ("monthly_weekday:3", "monthly_weekday:3"),
        ("FREQ=WEEKLY", "weekly:1"),
        ("RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU", "weekly:2"),
        ("FREQ=DAILY", "daily:1"),
        ("FREQ=MONTHLY", "monthly_date"),
        ("FREQ=MONTHLY;INTERVAL=3", "monthly:3"),
        ("FREQ=MONTHLY;BYDAY=2TU", "monthly_weekday"),
        ("FREQ=YEARLY", "yearly"),
        ("", None),
        (None, None),
    ],
)
def test_a_written_rule_is_stored_in_the_app_s_own_words(written, stored):
    assert normalize_rule(written) == stored


@pytest.mark.parametrize("written", ["FREQ=WEEKLY;BYDAY=MO,WE", "FREQ=WEEKLY;COUNT=5", "FREQ=HOURLY", "every tuesday"])
def test_what_the_app_cannot_repeat_is_refused_with_a_reason(written):
    with pytest.raises(ValueError):
        normalize_rule(written)
