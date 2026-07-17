"""Resurfacing (M5): occasionally float up old, undated, unfinished entries.

Pure DB logic, no AI (plan §2 Phase 3). Entries that have been sitting undated
and undone for weeks get one question — "still relevant?" — with three answers:
done, later (snooze), discard (archive).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemType
from workplanner.services import items as items_service

MIN_AGE_DAYS = 21
SNOOZE_DAYS = 14
DEFAULT_LIMIT = 3


def due(now: datetime | None = None, limit: int = DEFAULT_LIMIT) -> list[Item]:
    now = now or datetime.now()
    cutoff = now - timedelta(days=MIN_AGE_DAYS)
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.due_at.is_(None),
                    Item.type.in_([ItemType.TASK, ItemType.IDEA, ItemType.GOAL]),
                    Item.created_at <= cutoff,
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
                .order_by(Item.created_at)
                .limit(limit)
            ).all()
        )


def mark_done(item_id: int) -> None:
    items_service.set_done(item_id, True)


def later(item_id: int, now: datetime | None = None) -> None:
    """Snooze: out of resurfacing and the active dashboards for a while."""
    now = now or datetime.now()
    items_service.update(item_id, snoozed_until=now + timedelta(days=SNOOZE_DAYS))


def discard(item_id: int) -> None:
    items_service.archive(item_id)
