"""Public holidays per German state, computed (journal E119, GUPPI #1490)."""

from __future__ import annotations

from datetime import date

import pytest

from guppi.services import holidays


def _names(state: str, start: date, end: date) -> dict[date, str]:
    return {day.start: day.name for day in holidays.public_days(state, start, end)}


def test_every_state_is_listed():
    assert len(holidays.STATES) == 16
    assert holidays.STATES["DE-BY"] == "Bayern"


def test_corpus_christi_only_where_it_is_a_holiday():
    assert "Fronleichnam" in _names("DE-BY", date(2027, 5, 27), date(2027, 5, 28)).values()
    assert _names("DE-NI", date(2027, 5, 27), date(2027, 5, 28)) == {}


def test_state_specific_days():
    march = (date(2027, 3, 8), date(2027, 3, 9))
    assert date(2027, 3, 8) in _names("DE-BE", *march)
    assert date(2027, 3, 8) not in _names("DE-BY", *march)
    assert date(2027, 10, 31) in _names("DE-NI", date(2027, 10, 31), date(2027, 11, 1))
    penance = (date(2027, 11, 17), date(2027, 11, 18))
    assert date(2027, 11, 17) in _names("DE-SN", *penance)
    assert date(2027, 11, 17) not in _names("DE-BY", *penance)


def test_range_over_new_year():
    days = holidays.public_days("DE-BY", date(2026, 12, 20), date(2027, 1, 10))
    starts = [day.start for day in days]
    assert starts == [date(2026, 12, 25), date(2026, 12, 26), date(2027, 1, 1), date(2027, 1, 6)]
    assert all(day.kind == "public" and day.end == day.start for day in days)
    assert days[2].name == "Neujahr"


def test_end_is_exclusive():
    assert holidays.public_days("DE-BY", date(2027, 1, 1), date(2027, 1, 1)) == []


def test_unknown_state():
    with pytest.raises(ValueError):
        holidays.public_days("XX", date(2027, 1, 1), date(2027, 2, 1))
