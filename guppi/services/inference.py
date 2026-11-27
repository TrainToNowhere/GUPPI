"""Inference log queries (M5) — the local answer to the Android cost dashboard.

Local inference is free, but latency and validation retries are what decide
between models (lesson learned #9), so those are what this measures.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select

from guppi.db.engine import session
from guppi.db.models import InferenceLog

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
