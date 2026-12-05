"""School holidays per German state, from OpenHolidays, cached on disk.

School holidays follow no rule — each state sets them — so they come from
openholidaysapi.org, the second feature (after the web research) that talks to
the internet. Only the state code and a year leave the machine, and only once a
state is chosen in the settings.

The cache is a JSON file in the data folder, not a table: it is no user data,
needs no migration, stays out of the backup and can be fetched again at any
time. A year with periods is trusted for 30 days, a year without (not yet
published) for 7. When a fetch fails, an expired cache is still shown — an old
answer from the same source is better than none; only a year never fetched is
reported as unavailable (journal E119, GUPPI #1490).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta

import requests

from guppi.paths import data_dir
from guppi.services.holidays import STATES, Holiday

log = logging.getLogger(__name__)

API_URL = "https://openholidaysapi.org/SchoolHolidays"
CACHE_FILE = "school_holidays.json"
TIMEOUT_SECONDS = 5
TTL_WITH_DAYS = timedelta(days=30)
TTL_EMPTY = timedelta(days=7)

# One reader-writer of the cache at a time: the calendar pages quickly and the
# web server answers in threads; without it two requests fetch the same year
# and the later write drops what the earlier one added.
_LOCK = threading.Lock()

Period = tuple[date, date, str]


def parse(rows: list[dict]) -> list[Period]:
    """The API's rows as (start, end, German name); `end` is inclusive."""
    periods: list[Period] = []
    for row in rows:
        names = {entry.get("language"): entry.get("text") for entry in row.get("name") or []}
        name = names.get("DE") or next(iter(names.values()), None)
        if not name:
            raise ValueError("a school holiday without a name")
        periods.append((date.fromisoformat(row["startDate"]), date.fromisoformat(row["endDate"]), name))
    return periods


def fetch_year(state: str, year: int) -> list[Period]:
    """Ask OpenHolidays for one state and year. Raises on any failure."""
    response = requests.get(
        API_URL,
        params={
            "countryIsoCode": "DE",
            "subdivisionCode": state,
            "languageIsoCode": "DE",
            "validFrom": f"{year}-01-01",
            "validTo": f"{year}-12-31",
        },
        headers={"Accept": "application/json"},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return parse(response.json())


def _cache_path():
    return data_dir() / CACHE_FILE


def _load() -> dict:
    try:
        cache = json.loads(_cache_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.warning("school holiday cache unreadable, fetching again")
        return {}
    return cache if isinstance(cache, dict) else {}


def _write(cache: dict) -> None:
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _cached(entry) -> tuple[datetime, list[Period]] | None:
    """A cache entry as (fetched, periods), or None when it is not readable."""
    try:
        fetched = datetime.fromisoformat(entry["fetched"])
        periods = [(date.fromisoformat(start), date.fromisoformat(end), str(name))
                   for start, end, name in entry["days"]]
    except (KeyError, TypeError, ValueError):
        return None
    return fetched, periods


def school_days(
    state: str,
    start: date,
    end: date,
    *,
    fetch: Callable[[str, int], list[Period]] | None = None,
    now: datetime | None = None,
) -> tuple[list[Holiday], bool]:
    """School-holiday periods of `state` overlapping [start, end), and whether
    a needed year could not be had at all."""
    if state not in STATES:
        raise ValueError(f"unknown state: {state}")
    fetch = fetch or fetch_year
    now = now or datetime.now()
    with _LOCK:
        return _school_days(state, start, end, fetch, now)


def _school_days(
    state: str, start: date, end: date, fetch: Callable[[str, int], list[Period]], now: datetime
) -> tuple[list[Holiday], bool]:
    """The body of school_days, run under the cache lock."""
    cache = _load()
    per_state = cache.setdefault(state, {})
    if not isinstance(per_state, dict):
        per_state = cache[state] = {}
    changed = False
    unavailable = False
    periods: set[Period] = set()

    for year in range(start.year, max(start.year, (end - timedelta(days=1)).year) + 1):
        cached = _cached(per_state.get(str(year)))
        if cached is not None:
            fetched, year_periods = cached
            ttl = TTL_WITH_DAYS if year_periods else TTL_EMPTY
            fresh = now - fetched < ttl
        else:
            year_periods, fresh = [], False
        if not fresh:
            try:
                year_periods = fetch(state, year)
            except Exception as error:  # noqa: BLE001 — any failure means "not now"
                log.warning("school holidays %s %s not fetched: %s", state, year, error)
                if cached is None:
                    unavailable = True
            else:
                per_state[str(year)] = {
                    "fetched": now.isoformat(),
                    "days": [[s.isoformat(), e.isoformat(), name] for s, e, name in year_periods],
                }
                changed = True
        periods.update(year_periods)

    if changed:
        try:
            _write(cache)
        except OSError as error:
            log.warning("school holiday cache not written: %s", error)

    days = [
        Holiday(start=s, end=e, name=name, kind="school")
        for s, e, name in sorted(periods)
        if s < end and e >= start
    ]
    return days, unavailable
