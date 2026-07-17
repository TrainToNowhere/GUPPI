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
