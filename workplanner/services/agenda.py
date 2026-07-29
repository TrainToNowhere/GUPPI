"""Data access for ASK/REVIEW/briefing: period queries, search, backlog.

Questions about a period get REAL data over that period (lesson learned #2).
All data handed to the model carries weekdays (lesson learned #3) — formatted
here, never computed by the model.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import String, cast, or_, select

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemType
from workplanner.llm.prompts import format_date

BACKLOG_MIN_AGE_DAYS = 3


def list_between(start: datetime, end: datetime) -> list[Item]:
    """All non-archived entries due in [start, end] — the list_agenda logic."""
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.archived_at.is_(None), Item.due_at >= start, Item.due_at <= end)
                .order_by(Item.due_at)
            ).all()
        )


def search(keywords: list[str], limit: int = 30) -> list[Item]:
    keywords = [k for k in keywords if k.strip()]
    if not keywords:
        return []
    clauses = []
    for keyword in keywords:
        pattern = f"%{keyword}%"
        clauses.append(
            or_(
                Item.title.ilike(pattern),
                Item.notes.ilike(pattern),
                Item.category.ilike(pattern),
                cast(Item.tags, String).ilike(pattern),
            )
        )
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.archived_at.is_(None), or_(*clauses))
                .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
                .limit(limit)
            ).all()
        )


def done_between(start: datetime, end: datetime) -> list[Item]:
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.done.is_(True), Item.done_at >= start, Item.done_at <= end)
                .order_by(Item.done_at)
            ).all()
        )


def created_between(start: datetime, end: datetime) -> list[Item]:
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.created_at >= start, Item.created_at <= end, Item.archived_at.is_(None))
                .order_by(Item.created_at)
            ).all()
        )


def open_items(types: list[ItemType], now: datetime | None = None, limit: int = 30) -> list[Item]:
    """Open (undone, unarchived, unsnoozed) entries of the given types.

    Ordered dated-first by due date, so overdue entries lead the list.
    """
    now = now or datetime.now()
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.type.in_(types),
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
                .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
                .limit(limit)
            ).all()
        )


def open_tasks(now: datetime | None = None, limit: int = 30) -> list[Item]:
    """Open tasks/goals: overdue first, then by due date."""
    return open_items([ItemType.TASK, ItemType.GOAL], now, limit)


def backlog(now: datetime | None = None, limit: int = 10) -> list[Item]:
    """Undated, undone tasks/ideas that have been sitting for a few days."""
    now = now or datetime.now()
    cutoff = now - timedelta(days=BACKLOG_MIN_AGE_DAYS)
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.due_at.is_(None),
                    Item.type.in_([ItemType.TASK, ItemType.IDEA]),
                    Item.created_at <= cutoff,
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
                .order_by(Item.created_at)
                .limit(limit)
            ).all()
        )


def format_items(items: list[Item], include_status: bool = False) -> str:
    """English data labels (§5); weekdays always included."""
    if not items:
        return "(none)"
    lines = []
    for item in items:
        parts = [f"- [{item.type.value}] {item.title}"]
        if item.due_at is not None:
            time_part = f" {item.due_at.strftime('%H:%M')}" if item.due_at.strftime("%H:%M") != "00:00" else ""
            parts.append(f"due {format_date(item.due_at)}{time_part}")
        if item.category:
            parts.append(f"category: {item.category}")
        if item.priority is not None:
            parts.append(f"priority: {item.priority.value}")
        if include_status:
            parts.append("done" if item.done else "open")
        lines.append(" | ".join(parts))
    return "\n".join(lines)
