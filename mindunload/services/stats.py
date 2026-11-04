"""Usage statistics for the dashboard.

The inference log already carries every call, what it cost in latency and how
many tokens went in and out; the items table knows how many entries a user
created, of what type, with what category. One service puts both on the same
page so the dashboard does not have to ask for them separately.

OpenRouter credits are read separately because they live outside this machine
and can fail in three different ways (no key, no network, paid plan with no
exposed balance). The dashboard gets a snapshot — fetched on each load, cached
lightly — and falls back to a short reason so the panel never looks broken.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import requests
from sqlalchemy import case, func, select

from mindunload.db.engine import session
from mindunload.db.models import Capture, InferenceLog, Item, ItemType

# The window the dashboard reports on: the same 30 days the inference service
# uses for its model comparison, so both halves of the matrix agree.
DEFAULT_DAYS = 30

log = logging.getLogger(__name__)

# The price catalogue the cost estimate needs. Kept for half an hour — long
# enough that a dashboard reload does not hammer the provider, short enough
# that a price change shows up the same day.
PRICE_CACHE_SECONDS = 1800
_price_cache: tuple[float, dict[str, tuple[float, float]]] | None = None


# --- items ---------------------------------------------------------------


def item_counts(now: datetime | None = None) -> dict:
    """Totals by type and a top-by-category list.

    The category list is the headline the user asked for: how many entries
    landed where. Archived entries are left out everywhere on this page — the
    dashboard shows what is there, not what once was there. Entries without a
    category get their own counter instead of a row in the category list.
    """
    now = now or datetime.now()
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_week = start_of_today - timedelta(days=now.weekday())
    start_of_month = start_of_today.replace(day=1)

    with session() as s:
        # Totals per type, alive (not archived). The list views hide entries
        # 24 h after they are done, but here we want the plain picture.
        totals = dict(
            s.execute(
                select(Item.type, func.count(Item.id)).where(Item.archived_at.is_(None)).group_by(Item.type)
            ).all()
        )
        created_today = dict(
            s.execute(
                select(Item.type, func.count(Item.id))
                .where(Item.created_at >= start_of_today, Item.archived_at.is_(None))
                .group_by(Item.type)
            ).all()
        )
        created_week = dict(
            s.execute(
                select(Item.type, func.count(Item.id))
                .where(Item.created_at >= start_of_week, Item.archived_at.is_(None))
                .group_by(Item.type)
            ).all()
        )
        created_month = dict(
            s.execute(
                select(Item.type, func.count(Item.id))
                .where(Item.created_at >= start_of_month, Item.archived_at.is_(None))
                .group_by(Item.type)
            ).all()
        )

        # Top categories: skip NULL so the chart never has to draw "uncategorised"
        # as a row — the count below catches it instead.
        category_rows = s.execute(
            select(Item.category, Item.type, func.count(Item.id))
            .where(Item.archived_at.is_(None), Item.category.is_not(None))
            .group_by(Item.category, Item.type)
            .order_by(func.count(Item.id).desc())
        ).all()
        uncategorised = s.scalar(
            select(func.count(Item.id)).where(
                Item.archived_at.is_(None), Item.category.is_(None)
            )
        )

    by_type = {kind.value: 0 for kind in ItemType}
    by_type.update({k.value if hasattr(k, "value") else k: v for k, v in totals.items()})

    return {
        "by_type": by_type,
        "today": {k.value if hasattr(k, "value") else k: v for k, v in created_today.items()},
        "this_week": {k.value if hasattr(k, "value") else k: v for k, v in created_week.items()},
        "this_month": {k.value if hasattr(k, "value") else k: v for k, v in created_month.items()},
        "top_categories": [
            {"category": cat, "type": typ.value if hasattr(typ, "value") else typ, "count": cnt}
            for cat, typ, cnt in category_rows[:15]
        ],
        "uncategorised": int(uncategorised or 0),
    }


def captures_processed(now: datetime | None = None) -> dict:
    """How many chat inputs the worker has turned into entries.

    A capture is one chat message; the rows it produced are linked through
    source_capture_id. The count is what the dashboard calls "Eingaben
    verarbeitet" — independent of how many items one input split into.
    """
    now = now or datetime.now()
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with session() as s:
        # Captures in DONE state, in the requested window.
        done = func.sum(case((Capture.status == "DONE", 1), else_=0))
        failed = func.sum(case((Capture.status == "FAILED", 1), else_=0))
        rows = s.execute(
            select(done, failed, func.count(Capture.id)).where(Capture.created_at >= start_of_today)
        ).one()
    return {
        "today": int(rows[2] or 0),
        "today_done": int(rows[0] or 0),
        "today_failed": int(rows[1] or 0),
    }


# --- inference -----------------------------------------------------------


def model_matrix(now: datetime | None = None, days: int = DEFAULT_DAYS) -> list[dict]:
    """One row per model: token spend and inference health in a single table.

    The old dashboard showed the same models twice — once with their token
    totals and their price, once with their latency and their retries. Two
    tables about the same thing is one table too many, and comparing a model
    needs both halves at once: a cheap model that times out is not the cheap
    model.

    So this merges the two sources: the token sums from the inference log and
    the latency/throughput figures the inference service already computes.
    """
    from mindunload.services import inference as inference_service

    tokens = {row["model"]: row for row in token_totals(now, days)["models"]}
    matrix: list[dict] = []
    for entry in inference_service.by_model(now, days):
        model = entry["model"]
        spend = tokens.get(model, {})
        calls = int(entry.get("calls") or 0)
        retries = int(entry.get("retries") or 0)
        matrix.append(
            {
                "model": model,
                "display": spend.get("display") or model,
                "provider": spend.get("provider") or ("openrouter" if model.startswith("openrouter/") else "local"),
                "features": entry.get("features") or [],
                "calls": calls,
                "prompt_tokens": int(spend.get("prompt_tokens") or 0),
                "output_tokens": int(spend.get("output_tokens") or 0),
                "total_tokens": int(spend.get("total_tokens") or 0),
                "cost": float(spend.get("cost") or 0.0),
                "priced": bool(spend.get("priced", True)),
                "avg_ms": int(entry.get("avg_ms") or 0),
                "tokens_per_second": entry.get("tokens_per_second"),
                "retries": retries,
                # The share of calls that had to be asked twice — the number
                # that says whether a model is reliable, not merely fast.
                "retry_rate": (retries / calls) if calls else 0.0,
                "tokens_per_call": (
                    int(spend.get("total_tokens") or 0) / calls if calls else 0
                ),
            }
        )
    return sorted(matrix, key=lambda row: row["calls"], reverse=True)


def budget(now: datetime | None = None, days: int = DEFAULT_DAYS) -> dict:
    """What the month cost and what the whole window cost.

    The credit panel says how much is left; this says how fast it goes. The
    month is the number that matters — it is the one the next bill is built
    from.
    """
    now = now or datetime.now()
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    cutoff = now - timedelta(days=days)
    prices = _price_map()
    with session() as s:
        rows = s.execute(
            select(
                InferenceLog.created_at,
                InferenceLog.model,
                InferenceLog.prompt_tokens,
                InferenceLog.output_tokens,
            ).where(InferenceLog.created_at >= cutoff)
        ).all()

    month_cost = 0.0
    month_calls = 0
    month_tokens = 0
    month_remote_calls = 0
    total_cost = 0.0
    total_calls = 0
    total_tokens = 0
    for created_at, model, prompt, output in rows:
        prompt = int(prompt or 0)
        output = int(output or 0)
        cost = _cost_for(model, prompt, output, prices)
        total_calls += 1
        total_tokens += prompt + output
        total_cost += cost
        if created_at >= start_of_month:
            month_calls += 1
            month_tokens += prompt + output
            month_cost += cost
            if model.startswith("openrouter/"):
                month_remote_calls += 1
    return {
        "month_cost": round(month_cost, 6),
        "month_calls": month_calls,
        "month_tokens": month_tokens,
        "month_remote_calls": month_remote_calls,
        "total_cost": round(total_cost, 6),
        "total_calls": total_calls,
        "total_tokens": total_tokens,
        "cost_per_call": (total_cost / total_calls) if total_calls else 0.0,
    }


def token_totals(now: datetime | None = None, days: int = DEFAULT_DAYS) -> dict:
    """Aggregated token usage and an estimated cost per provider/model.

    The local provider writes only prompt/output tokens and has no price tag —
    the cost column only fills up for entries where the label starts with
    "openrouter/". Cost is read from the cached catalogue the settings already
    keep fresh; nothing is fetched twice for the dashboard.
    """
    now = now or datetime.now()
    cutoff = now - timedelta(days=days)
    with session() as s:
        rows = s.execute(
            select(
                InferenceLog.model,
                func.coalesce(func.sum(InferenceLog.prompt_tokens), 0),
                func.coalesce(func.sum(InferenceLog.output_tokens), 0),
                func.count(InferenceLog.id),
            )
            .where(InferenceLog.created_at >= cutoff)
            .group_by(InferenceLog.model)
            .order_by(func.count(InferenceLog.id).desc())
        ).all()
    return _by_model_with_costs(rows)


def _by_model_with_costs(rows) -> dict:
    """Attach the per-model cost the catalogue knows about, and sum everything.

    The catalogue is fetched once an hour for the settings dropdown; reusing
    it here means the dashboard never makes a second network call. OpenRouter's
    own prices are per token; we multiply by the totals and report dollars.
    """
    from mindunload.llm import openrouter

    prices = _price_map()
    models = []
    total_prompt = 0
    total_output = 0
    total_cost = 0.0
    remote_prompt = 0
    remote_output = 0
    remote_cost = 0.0
    for model, prompt, output, calls in rows:
        prompt = int(prompt or 0)
        output = int(output or 0)
        calls = int(calls or 0)
        cost = _cost_for(model, prompt, output, prices)
        is_remote = model.startswith("openrouter/")
        # Whether the price is known is its own question: a free cloud model
        # costs 0 dollars, and an unknown price must not look the same.
        priced = (not is_remote) or _has_price(model, prices)
        total_prompt += prompt
        total_output += output
        total_cost += cost
        if is_remote:
            remote_prompt += prompt
            remote_output += output
            remote_cost += cost
        # The model's own name without the "openrouter/" prefix makes the row
        # easier to read; the prefix stays visible as a small label.
        display = model.split("/", 1)[-1] if is_remote else model
        provider = "openrouter" if is_remote else "local"
        models.append(
            {
                "model": model,
                "display": display,
                "provider": provider,
                "calls": calls,
                "prompt_tokens": prompt,
                "output_tokens": output,
                "total_tokens": prompt + output,
                "cost": cost,
                "priced": priced,
            }
        )
    return {
        "models": models,
        "total_prompt_tokens": total_prompt,
        "total_output_tokens": total_output,
        "total_tokens": total_prompt + total_output,
        "total_cost": total_cost,
        "remote_prompt_tokens": remote_prompt,
        "remote_output_tokens": remote_output,
        "remote_cost": remote_cost,
        "remote_calls": sum(m["calls"] for m in models if m["provider"] == "openrouter"),
    }


def _price_map() -> dict[str, tuple[float, float]]:
    """prompt/completion dollars per token, keyed by model id.

    The catalogue ships prices as dollars per token; we keep them that way and
    multiply by the totals. Missing or unknown prices fall through to None so
    the caller can render "?" instead of inventing a number.

    The catalogue is fetched from the provider when it is not cached yet — the
    dashboard has to know the prices to say what a call cost. The result is
    kept for half an hour, including when the fetch failed: an offline
    machine must not try the network again on every dashboard load.
    """
    global _price_cache
    if (
        _price_cache is not None
        and time.monotonic() - _price_cache[0] < PRICE_CACHE_SECONDS
    ):
        return _price_cache[1]

    from mindunload.llm import openrouter

    entries = openrouter.refresh_models()
    out: dict[str, tuple[float, float]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        model_id = entry.get("id")
        pricing = entry.get("pricing") or {}
        if not model_id:
            continue
        try:
            prompt = float(pricing.get("prompt")) if pricing.get("prompt") is not None else None
            completion = float(pricing.get("completion")) if pricing.get("completion") is not None else None
        except (TypeError, ValueError):
            prompt, completion = None, None
        if prompt is None and completion is None:
            continue
        out[model_id] = (prompt or 0.0, completion or 0.0)
    _price_cache = (time.monotonic(), out)
    return out


def _has_price(model: str, prices: dict) -> bool:
    """Whether the catalogue knows a price for this model."""
    if not model.startswith("openrouter/"):
        return True
    return model.split("/", 1)[1] in prices


def _cost_for(model: str, prompt: int, output: int, prices: dict) -> float:
    """Dollars spent on this model, or 0 when no price is known."""
    if not model.startswith("openrouter/"):
        return 0.0
    model_id = model.split("/", 1)[1]
    pair = prices.get(model_id)
    if pair is None:
        return 0.0
    return round(prompt * pair[0] + output * pair[1], 6)


def token_history(now: datetime | None = None, days: int = 30) -> list[dict]:
    """One bucket per day, with totals split by provider.

    Days with no traffic are kept as zeros so the chart keeps a real time axis.
    Local-only rows and cloud rows are summed separately so the chart can show
    "what left the house" alongside "what stayed here".
    """
    now = now or datetime.now()
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    buckets: dict[datetime, dict] = {
        start + timedelta(days=i): {
            "prompt_tokens": 0,
            "output_tokens": 0,
            "remote_prompt_tokens": 0,
            "remote_output_tokens": 0,
            "cost": 0.0,
            "calls": 0,
            "remote_calls": 0,
        }
        for i in range(days)
    }
    prices = _price_map()
    with session() as s:
        rows = s.execute(
            select(
                InferenceLog.created_at,
                InferenceLog.model,
                InferenceLog.prompt_tokens,
                InferenceLog.output_tokens,
            ).where(InferenceLog.created_at >= start)
        ).all()
    for created_at, model, prompt, output in rows:
        key = created_at.replace(hour=0, minute=0, second=0, microsecond=0)
        bucket = buckets.get(key)
        if bucket is None:
            continue
        prompt = int(prompt or 0)
        output = int(output or 0)
        bucket["prompt_tokens"] += prompt
        bucket["output_tokens"] += output
        bucket["calls"] += 1
        if model.startswith("openrouter/"):
            bucket["remote_prompt_tokens"] += prompt
            bucket["remote_output_tokens"] += output
            bucket["remote_calls"] += 1
            bucket["cost"] += _cost_for(model, prompt, output, prices)
    return [
        {
            "day": day.date().isoformat(),
            **bucket,
        }
        for day, bucket in sorted(buckets.items())
    ]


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


def credits_snapshot(force: bool = False) -> CreditsSnapshot:
    """What the dashboard should display about OpenRouter credit balance.

    Reads from a short cache so a slow network does not make the page sit on
    a spinner. The settings already store the API key — if the user has not
    stored one, this returns "no_key" and never makes the call.

    The cloud switch does not matter here: the switch says whether inputs may
    leave this machine, but the credit is a property of the account either
    way. A user who turned the switch off still wants to see what is left.
    """
    global _credits_cache
    from mindunload.services import settings

    api_key = (settings.get("openrouter_api_key") or "").strip()
    if not api_key:
        _credits_cache = CreditsSnapshot("no_key", None, None, None, None, None, time.monotonic())
        return _credits_cache

    if (
        not force
        and _credits_cache is not None
        and _credits_cache.fetched_at is not None
        and time.monotonic() - _credits_cache.fetched_at < CREDITS_CACHE_SECONDS
    ):
        return _credits_cache


    snapshot = _fetch_credits(api_key)
    _credits_cache = snapshot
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
