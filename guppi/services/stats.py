"""The OpenRouter balance for the statistics page.

The period figures (entries, AI usage) live in stats_period.py; this service is
only about the credits. They are read separately because they live outside this
machine and can fail in three different ways (no key, no network, paid plan
with no exposed balance). The page gets a snapshot — fetched on each load,
cached lightly — and falls back to a short reason so the card never looks
broken.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import requests

log = logging.getLogger(__name__)


# --- OpenRouter credits --------------------------------------------------


@dataclass(frozen=True)
class CreditsSnapshot:
    """What the dashboard shows about the OpenRouter account.

    The HTTP call to /credits only makes sense when a key is stored; without
    one we report "no key" so the panel can say so without asking the user.
    `remaining` is total_credits - total_usage when both are present,
    otherwise None — the provider does not always expose both.
    """

    state: str  # "ok" | "no_key" | "error"
    remaining: float | None
    total: float | None
    used: float | None
    currency: str | None
    error: str | None = None
    fetched_at: float | None = None


# Keep the credit snapshot from a dashboard refresh that happens twice a
# second. Two minutes is short enough that the user gets a fresh number when
# they come back to the page, and long enough that a manual reload doesn't
# stampede the provider.
CREDITS_CACHE_SECONDS = 120
_credits_cache: CreditsSnapshot | None = None
_credits_key: str | None = None  # the key the cached snapshot was read with


def credits_snapshot(force: bool = False) -> CreditsSnapshot:
    """What the dashboard should display about OpenRouter credit balance.

    Reads from a short cache so a slow network does not make the page sit on
    a spinner. The settings already store the API key — if the user has not
    stored one, this returns "no_key" and never makes the call.

    The cloud switch does not matter here: the switch says whether inputs may
    leave this machine, but the credit is a property of the account either
    way. A user who turned the switch off still wants to see what is left.
    """
    global _credits_cache, _credits_key
    from guppi.services import settings

    api_key = (settings.get("openrouter_api_key") or "").strip()
    if not api_key:
        _credits_cache = CreditsSnapshot("no_key", None, None, None, None, None, time.monotonic())
        _credits_key = None
        return _credits_cache

    if (
        not force
        and _credits_key == api_key  # another key is another account: ask again
        and _credits_cache is not None
        and _credits_cache.fetched_at is not None
        and time.monotonic() - _credits_cache.fetched_at < CREDITS_CACHE_SECONDS
    ):
        return _credits_cache


    snapshot = _fetch_credits(api_key)
    _credits_cache, _credits_key = snapshot, api_key
    return snapshot


def _fetch_credits(api_key: str) -> CreditsSnapshot:
    """The actual HTTP call — kept tiny because errors are expected.

    OpenRouter's /credits endpoint is documented but optional: paid accounts
    may return a different shape (no total_credits at all), free accounts may
    return zero. We treat both as "ok" with whatever the body said, and only
    raise state to "error" when the call itself failed.
    """
    url = "https://openrouter.ai/api/v1/credits"
    try:
        response = requests.get(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=(4, 8),
        )
    except requests.RequestException as error:
        return CreditsSnapshot("error", None, None, None, None, f"{type(error).__name__}", time.monotonic())

    if response.status_code != 200:
        return CreditsSnapshot(
            "error",
            None,
            None,
            None,
            None,
            f"HTTP {response.status_code}",
            time.monotonic(),
        )

    try:
        body = response.json()
    except ValueError as error:
        return CreditsSnapshot("error", None, None, None, None, str(error), time.monotonic())

    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        return CreditsSnapshot("ok", None, None, None, None, None, time.monotonic())

    def _money(value) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    total = _money(data.get("total_credits"))
    used = _money(data.get("total_usage"))
    remaining = None
    if total is not None and used is not None:
        remaining = round(total - used, 6)
    return CreditsSnapshot("ok", remaining, total, used, "USD", None, time.monotonic())
