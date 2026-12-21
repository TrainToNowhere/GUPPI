"""E152: run the test suite under a clock moved forward — which tests break on a later day?

Two tests broke on 02.12.2026 because their fixture date had slipped into the past while the code read the real clock
(`test_transfer`, E149). The user did not want `faketime` installed; this pytest plugin does the same for Python:
before anything imports GUPPI it replaces `datetime.datetime` and `datetime.date` with subclasses whose `now()`,
`today()` and `utcnow()` answer the real moment plus CLOCK_SHIFT_DAYS. Everything else (arithmetic, parsing,
`isinstance` both ways) behaves as the real classes — the metaclass trick freezegun uses.

    CLOCK_SHIFT_DAYS=90 PYTHONPATH=curious-agent/tools .venv/bin/pytest -q -p shifted_clock

Not moved: SQLite's own `datetime('now')`, `time.time()`, and modules imported before the plugin (the standard
library's own, numpy, pandas, pydantic and fastapi). A failure under the shift is a lead to read, not yet a verdict: it can be such a seam.
"""

from __future__ import annotations

import datetime as _module
import os
from datetime import timedelta

_REAL_DATETIME = _module.datetime
_REAL_DATE = _module.date
SHIFT = timedelta(days=float(os.environ.get("CLOCK_SHIFT_DAYS") or 0))


class _DatetimeMeta(type(_REAL_DATETIME)):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _REAL_DATETIME)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, _REAL_DATETIME)


class _DateMeta(type(_REAL_DATE)):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _REAL_DATE)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, _REAL_DATE)


class ShiftedDatetime(_REAL_DATETIME, metaclass=_DatetimeMeta):
    @classmethod
    def now(cls, tz=None):
        return _REAL_DATETIME.now(tz) + SHIFT

    @classmethod
    def today(cls):
        return _REAL_DATETIME.today() + SHIFT

    @classmethod
    def utcnow(cls):
        return _REAL_DATETIME.now(_module.timezone.utc).replace(tzinfo=None) + SHIFT

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        # A model field annotated `datetime` while the swap is in place: validate as the real class.
        return handler(_REAL_DATETIME)


class ShiftedDate(_REAL_DATE, metaclass=_DateMeta):
    @classmethod
    def today(cls):
        return (_REAL_DATETIME.now() + SHIFT).date()

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        return handler(_REAL_DATE)


# Loaded first, these keep the real classes and their own clock: C extensions that check the type at import (pandas
# segfaulted importing under the swap), and pydantic v1 (via fastapi), whose `class ConstrainedDate(date,
# metaclass=...)` clashes with the metaclass here ("metaclass conflict", 224 false failures).
for _name in ("numpy", "pandas", "pydantic", "pydantic.v1", "fastapi"):
    try:
        __import__(_name)
    except ImportError:
        pass

if SHIFT:
    _module.datetime = ShiftedDatetime
    _module.date = ShiftedDate


def pytest_report_header(config):
    return f"shifted clock: +{SHIFT.days} days (now reads {ShiftedDatetime.now():%Y-%m-%d})"
