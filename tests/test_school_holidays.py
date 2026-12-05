"""School holidays from OpenHolidays, cached per state and year (journal E119).

No test touches the network: every call passes a fake `fetch`, and the default
one is replaced by a function that fails the test.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from guppi.services import school_holidays

NOW = datetime(2026, 12, 1, 12, 0)

YEARS = {
    2026: [(date(2026, 12, 24), date(2027, 1, 8), "Weihnachtsferien")],
    2027: [
        (date(2026, 12, 24), date(2027, 1, 8), "Weihnachtsferien"),
        (date(2027, 5, 18), date(2027, 5, 28), "Pfingstferien"),
        (date(2027, 12, 24), date(2028, 1, 7), "Weihnachtsferien"),
    ],
    2028: [],
}


class FakeFetch:
    def __init__(self, fail: bool = False):
        self.calls: list[tuple[str, int]] = []
        self.fail = fail

    def __call__(self, state: str, year: int):
        self.calls.append((state, year))
        if self.fail:
            raise OSError("no network")
        return list(YEARS.get(year, []))


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))

    def no_network(state, year):
        raise AssertionError("a test must not reach the network")

    monkeypatch.setattr(school_holidays, "fetch_year", no_network)
    return tmp_path


def test_fetches_once_within_ttl():
    fetch = FakeFetch()
    days, unavailable = school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=fetch, now=NOW)
    assert [day.name for day in days] == ["Pfingstferien"]
    assert days[0].kind == "school" and days[0].end == date(2027, 5, 28)
    assert not unavailable
    school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=fetch, now=NOW + timedelta(days=29))
    assert fetch.calls == [("DE-BY", 2027)]


def test_refetches_after_ttl():
    fetch = FakeFetch()
    school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=fetch, now=NOW)
    school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=fetch, now=NOW + timedelta(days=31))
    assert len(fetch.calls) == 2


def test_empty_year_expires_sooner():
    fetch = FakeFetch()
    span = (date(2028, 3, 1), date(2028, 4, 1))
    school_holidays.school_days("DE-BY", *span, fetch=fetch, now=NOW)
    school_holidays.school_days("DE-BY", *span, fetch=fetch, now=NOW + timedelta(days=6))
    assert len(fetch.calls) == 1
    school_holidays.school_days("DE-BY", *span, fetch=fetch, now=NOW + timedelta(days=8))
    assert len(fetch.calls) == 2


def test_range_over_new_year_asks_both_years():
    fetch = FakeFetch()
    days, _ = school_holidays.school_days("DE-BY", date(2026, 12, 20), date(2027, 1, 10), fetch=fetch, now=NOW)
    assert sorted(fetch.calls) == [("DE-BY", 2026), ("DE-BY", 2027)]
    # The same period listed in both years is one period.
    assert [(day.start, day.name) for day in days] == [(date(2026, 12, 24), "Weihnachtsferien")]


def test_only_overlapping_periods():
    fetch = FakeFetch()
    days, _ = school_holidays.school_days("DE-BY", date(2027, 6, 1), date(2027, 7, 1), fetch=fetch, now=NOW)
    assert days == []


def test_failure_marks_unavailable_and_keeps_cache():
    school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=FakeFetch(), now=NOW)
    failing = FakeFetch(fail=True)
    later = NOW + timedelta(days=40)
    days, unavailable = school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=failing, now=later)
    assert [day.name for day in days] == ["Pfingstferien"]  # the stale cache is better than nothing
    assert not unavailable
    days, unavailable = school_holidays.school_days("DE-BY", date(2028, 5, 1), date(2028, 6, 1), fetch=failing, now=later)
    assert days == [] and unavailable


def test_broken_cache_file_is_refetched(data_dir):
    (data_dir / school_holidays.CACHE_FILE).write_text("{not json", encoding="utf-8")
    fetch = FakeFetch()
    days, unavailable = school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=fetch, now=NOW)
    assert [day.name for day in days] == ["Pfingstferien"] and not unavailable
    assert fetch.calls == [("DE-BY", 2027)]


def test_unknown_state():
    with pytest.raises(ValueError):
        school_holidays.school_days("XX", date(2027, 1, 1), date(2027, 2, 1), fetch=FakeFetch(), now=NOW)


def test_parse_reads_the_api_shape():
    rows = [{"startDate": "2027-05-18", "endDate": "2027-05-28",
             "name": [{"language": "EN", "text": "Whitsun"}, {"language": "DE", "text": "Pfingstferien"}]}]
    assert school_holidays.parse(rows) == [(date(2027, 5, 18), date(2027, 5, 28), "Pfingstferien")]


def test_parallel_requests_fetch_once_and_lose_nothing(data_dir):
    import threading
    import time

    fetch = FakeFetch()

    def slow(state, year):
        time.sleep(0.05)
        return fetch(state, year)

    def run(state):
        school_holidays.school_days(state, date(2027, 5, 1), date(2027, 6, 1), fetch=slow, now=NOW)

    threads = [threading.Thread(target=run, args=(state,)) for state in ("DE-BY", "DE-BY", "DE-NW", "DE-BY")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(fetch.calls) == [("DE-BY", 2027), ("DE-NW", 2027)]
    import json
    cache = json.loads((data_dir / school_holidays.CACHE_FILE).read_text(encoding="utf-8"))
    assert set(cache) == {"DE-BY", "DE-NW"}


def test_parse_falls_back_to_another_language_and_needs_a_name():
    rows = [{"startDate": "2027-05-18", "endDate": "2027-05-28", "name": [{"language": "EN", "text": "Whitsun"}]}]
    assert school_holidays.parse(rows)[0][2] == "Whitsun"
    with pytest.raises(ValueError):
        school_holidays.parse([{"startDate": "2027-05-18", "endDate": "2027-05-28", "name": []}])


def test_one_failing_year_of_two(data_dir):
    def half(state, year):
        if year == 2026:
            raise OSError("down")
        return list(YEARS[year])

    days, unavailable = school_holidays.school_days("DE-BY", date(2026, 12, 20), date(2027, 1, 10), fetch=half, now=NOW)
    assert unavailable
    assert [day.name for day in days] == ["Weihnachtsferien"]  # from the 2027 answer


def test_unwritable_cache_still_answers(monkeypatch):
    def refuse(cache):
        raise OSError("read-only")

    monkeypatch.setattr(school_holidays, "_write", refuse)
    days, unavailable = school_holidays.school_days("DE-BY", date(2027, 5, 1), date(2027, 6, 1), fetch=FakeFetch(), now=NOW)
    assert [day.name for day in days] == ["Pfingstferien"] and not unavailable
