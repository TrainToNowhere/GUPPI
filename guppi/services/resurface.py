"""Resurfacing (M5): occasionally float up old, undated, unfinished entries.

Pure DB logic, no AI (plan §2 Phase 3). Entries that have been sitting undated
and undone for weeks lead the reminders on the overview (services/selection.py),
which also answer them: done, later, archived.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType

MIN_AGE_DAYS = 21
DEFAULT_LIMIT = 3


def due(now: datetime | None = None, limit: int | None = DEFAULT_LIMIT) -> list[Item]:
    now = now or datetime.now()
    cutoff = now - timedelta(days=MIN_AGE_DAYS)
    statement = (
        select(Item)
        .where(
            Item.archived_at.is_(None),
            Item.done.is_(False),
            Item.due_at.is_(None),
            Item.plan_kind.is_(None),
            Item.type.in_([ItemType.TASK, ItemType.IDEA, ItemType.GOAL]),
            Item.created_at <= cutoff,
            or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
        )
        .order_by(Item.created_at)
    )
    if limit is not None:
        statement = statement.limit(limit)
    with session() as s:
        return list(s.scalars(statement).all())
