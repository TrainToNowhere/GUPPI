"""Date support handed to the model must be deterministic (plan §5, lessons #3/#4)."""

from datetime import datetime, timedelta

from workplanner.llm import prompts


def test_format_date_carries_the_weekday():
    assert prompts.format_date(datetime(2026, 8, 10)) == "2026-08-10 (Mon)"


def test_upcoming_weekdays_covers_each_weekday_once_and_only_in_the_future():
    now = datetime(2026, 7, 17, 13, 54)  # a Friday
    entries = dict(part.split("=") for part in prompts.upcoming_weekdays(now).split(", "))

    assert len(entries) == 7  # every weekday name exactly once
    for name, iso in entries.items():
        day = datetime.fromisoformat(iso)
        assert day.date() > now.date(), f"{name} must be in the future"
        assert prompts.WEEKDAYS_EN[day.weekday()] == name, f"{name} maps to the wrong date"
        assert day - now < timedelta(days=8)


def test_upcoming_weekdays_resolves_a_weekday_to_its_next_occurrence():
    # Measured failure case: on Fri 2026-07-17 the model answered Wed 07-22 for
    # "Donnerstag"; the table must hand it 07-23 so it never has to compute.
    entries = dict(part.split("=") for part in prompts.upcoming_weekdays(datetime(2026, 7, 17)).split(", "))
    assert entries["Thu"] == "2026-07-23"
    assert entries["Sat"] == "2026-07-18"  # tomorrow
    assert entries["Fri"] == "2026-07-24"  # today's weekday means NEXT week


def test_current_date_line_gives_today_and_the_table():
    line = prompts.current_date_line(datetime(2026, 7, 17, 13, 54))
    assert "Current date: 2026-07-17 (Fri), time 13:54." in line
    assert "Thu=2026-07-23" in line
