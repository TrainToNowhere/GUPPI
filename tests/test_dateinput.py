"""The typed-date parser behind the TUI item dialog."""

from datetime import datetime

import pytest

from workplanner.tui.dateinput import DueFormatError, format_due_input, parse_due

NOW = datetime(2026, 7, 22, 15, 30)  # a Wednesday


@pytest.mark.parametrize(
    "text,expected",
    [
        ("", None),
        ("   ", None),
        ("31.12.2026", datetime(2026, 12, 31, 0, 0)),
        ("31.12.2026 14:30", datetime(2026, 12, 31, 14, 30)),
        ("31.12.26", datetime(2026, 12, 31, 0, 0)),
        ("31.12.", datetime(2026, 12, 31, 0, 0)),  # year falls back to today's
        ("1.8.", datetime(2026, 8, 1, 0, 0)),
        ("2026-12-31 09:00", datetime(2026, 12, 31, 9, 0)),
        ("heute", datetime(2026, 7, 22, 0, 0)),
        ("HEUTE 08:15", datetime(2026, 7, 22, 8, 15)),
        ("today", datetime(2026, 7, 22, 0, 0)),
        ("morgen", datetime(2026, 7, 23, 0, 0)),
        ("tomorrow 07:00", datetime(2026, 7, 23, 7, 0)),
        ("+3", datetime(2026, 7, 25, 0, 0)),
        ("+0 23:59", datetime(2026, 7, 22, 23, 59)),
        ("31.12.2026 14.30", datetime(2026, 12, 31, 14, 30)),  # dot as time separator
    ],
)
def test_parses_accepted_formats(text, expected):
    assert parse_due(text, now=NOW) == expected


@pytest.mark.parametrize(
    "text",
    [
        "irgendwann",
        "32.12.2026",  # no such day
        "31.13.2026",  # no such month
        "29.2.2026",  # 2026 is not a leap year
        "31.12.2026 25:00",
        "31.12.2026 14:60",
        "31.12.2026 14:30 extra",
        "12/31/2026",
    ],
)
def test_rejects_garbage(text):
    with pytest.raises(DueFormatError):
        parse_due(text, now=NOW)


def test_round_trips_through_the_input_field():
    for value in (None, datetime(2026, 12, 31, 0, 0), datetime(2026, 12, 31, 14, 30)):
        assert parse_due(format_due_input(value), now=NOW) == value
