"""Inference log queries (M5) — the local answer to the Android cost dashboard.

Local inference is free, but latency and validation retries are what decide
between models (lesson learned #9), so those are what this measures.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select

from workplanner.db.engine import session
from workplanner.db.models import InferenceLog

DEFAULT_DAYS = 30


def summary(now: datetime | None = None, days: int = DEFAULT_DAYS) -> list[dict]:
    """Per model and feature: call count, average latency, throughput, retries."""
    now = now or datetime.now()
    cutoff = now - timedelta(days=days)
    with session() as s:
        rows = s.execute(
            select(
                InferenceLog.model,
                InferenceLog.feature,
                func.count(InferenceLog.id),
                func.avg(InferenceLog.duration_ms),
                func.sum(InferenceLog.duration_ms),
                func.sum(InferenceLog.output_tokens),
                func.sum(InferenceLog.validation_retries),
            )
            .where(InferenceLog.created_at >= cutoff)
            .group_by(InferenceLog.model, InferenceLog.feature)
            .order_by(func.count(InferenceLog.id).desc())
        ).all()

    result = []
    for model, feature, calls, avg_ms, total_ms, output_tokens, retries in rows:
        result.append(
            {
                "model": model,
                "feature": feature,
                "calls": calls,
                "avg_ms": int(avg_ms or 0),
                "tokens_per_second": (output_tokens / (total_ms / 1000)) if output_tokens and total_ms else None,
                "retries": int(retries or 0),
            }
        )
    return result


def recent(limit: int = 50) -> list[InferenceLog]:
    with session() as s:
        return list(
            s.scalars(select(InferenceLog).order_by(InferenceLog.created_at.desc()).limit(limit)).all()
        )


def today_stats(now: datetime | None = None) -> dict:
    """The headline numbers for the dashboard, all from today's log rows.

    Local inference is free, so there is no cost figure here — what a model
    costs on this machine is latency and retries, and those are what these are.
    """
    now = now or datetime.now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    with session() as s:
        calls, total_ms, output_tokens, retries, models = s.execute(
            select(
                func.count(InferenceLog.id),
                func.sum(InferenceLog.duration_ms),
                func.sum(InferenceLog.output_tokens),
                func.sum(InferenceLog.validation_retries),
                func.count(func.distinct(InferenceLog.model)),
            ).where(InferenceLog.created_at >= start)
        ).one()
        yesterday = s.scalar(
            select(func.count(InferenceLog.id)).where(
                InferenceLog.created_at >= start - timedelta(days=1),
                InferenceLog.created_at < start,
            )
        )
    calls = int(calls or 0)
    total_ms = int(total_ms or 0)
    return {
        "calls": calls,
        "calls_delta": calls - int(yesterday or 0),
        "avg_ms": int(total_ms / calls) if calls else 0,
        "tokens_per_second": (output_tokens / (total_ms / 1000)) if output_tokens and total_ms else None,
        "retries": int(retries or 0),
        "models": int(models or 0),
    }


def hourly(now: datetime | None = None, hours: int = 24) -> list[dict]:
    """One bucket per hour over the last `hours`: calls and average latency.

    Buckets with no traffic are kept as zeros so the chart keeps a real time
    axis instead of compressing the quiet stretches away.
    """
    now = now or datetime.now()
    top = now.replace(minute=0, second=0, microsecond=0)
    start = top - timedelta(hours=hours - 1)
    buckets = {start + timedelta(hours=i): [0, 0] for i in range(hours)}
    with session() as s:
        rows = s.execute(
            select(InferenceLog.created_at, InferenceLog.duration_ms).where(
                InferenceLog.created_at >= start
            )
        ).all()
    for created_at, duration_ms in rows:
        key = created_at.replace(minute=0, second=0, microsecond=0)
        if key in buckets:
            buckets[key][0] += 1
            buckets[key][1] += duration_ms or 0
    return [
        {
            "hour": hour,
            "calls": calls,
            "avg_ms": int(total / calls) if calls else 0,
        }
        for hour, (calls, total) in sorted(buckets.items())
    ]


def by_model(now: datetime | None = None, days: int = DEFAULT_DAYS) -> list[dict]:
    """Per model, with the features it serves — the mockup's model comparison."""
    rows = summary(now, days)
    merged: dict[str, dict] = {}
    for row in rows:
        entry = merged.setdefault(
            row["model"],
            {"model": row["model"], "features": [], "calls": 0, "total_ms": 0,
             "retries": 0, "tps_weight": 0.0, "tps_calls": 0},
        )
        entry["features"].append(row["feature"])
        entry["calls"] += row["calls"]
        entry["total_ms"] += row["avg_ms"] * row["calls"]
        entry["retries"] += row["retries"]
        if row["tokens_per_second"]:
            entry["tps_weight"] += row["tokens_per_second"] * row["calls"]
            entry["tps_calls"] += row["calls"]
    result = []
    for entry in merged.values():
        result.append(
            {
                "model": entry["model"],
                "features": entry["features"],
                "calls": entry["calls"],
                "avg_ms": int(entry["total_ms"] / entry["calls"]) if entry["calls"] else 0,
                "tokens_per_second": (
                    entry["tps_weight"] / entry["tps_calls"] if entry["tps_calls"] else None
                ),
                "retries": entry["retries"],
            }
        )
    return sorted(result, key=lambda r: r["calls"], reverse=True)
