"""Public holidays per German state, for the calendar's holiday layer.

Computed offline by the `holidays` package rather than from a table of our
own: it follows new state holidays (Berlin's Frauentag 2019, Mecklenburg-
Vorpommern's 2023), which a table here would miss silently. Holidays of single
municipalities (Augsburg's Friedensfest, Mariä Himmelfahrt in Bavaria's
Catholic communities) are not state-wide and stay out, as the package does by
default.

The layer is a display, not entries: nothing here touches the database
(journal E119, GUPPI #1490).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import holidays as holiday_rules

# ISO 3166-2 codes of the German states, as the setting `holiday_state` stores
# them and OpenHolidays (services/school_holidays.py) expects them.
STATES: dict[str, str] = {
    "DE-BW": "Baden-Württemberg",
    "DE-BY": "Bayern",
    "DE-BE": "Berlin",
    "DE-BB": "Brandenburg",
    "DE-HB": "Bremen",
    "DE-HH": "Hamburg",
    "DE-HE": "Hessen",
    "DE-MV": "Mecklenburg-Vorpommern",
    "DE-NI": "Niedersachsen",
    "DE-NW": "Nordrhein-Westfalen",
    "DE-RP": "Rheinland-Pfalz",
    "DE-SL": "Saarland",
    "DE-SN": "Sachsen",
    "DE-ST": "Sachsen-Anhalt",
    "DE-SH": "Schleswig-Holstein",
    "DE-TH": "Thüringen",
}


@dataclass(frozen=True)
class Holiday:
    """One public holiday or school-holiday period; `end` is inclusive."""

    start: date
    end: date
    name: str
    kind: str  # "public" or "school"


def public_days(state: str, start: date, end: date) -> list[Holiday]:
    """Every public holiday of `state` with start <= day < end, sorted."""
    if state not in STATES:
        raise ValueError(f"unknown state: {state}")
    if end <= start:
        return []
    rules = holiday_rules.country_holidays(
        "DE",
        subdiv=state.removeprefix("DE-"),
        years=range(start.year, end.year + 1),
        language="de",
    )
    return [
        Holiday(start=day, end=day, name=name, kind="public")
        for day, name in sorted(rules.items())
        if start <= day < end
    ]
