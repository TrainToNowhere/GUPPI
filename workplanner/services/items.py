"""Item CRUD and list queries.

Active lists follow the plan's rules: archived items are always excluded, and
done items / past appointments disappear 24 h after done_at / due_at
(DESKTOP_PLAN.md §5 "Ausblendregel"). Deleting means archiving.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, or_, select

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemLink, ItemType, Priority

HIDE_AFTER = timedelta(hours=24)


def _active_filter(query, now: datetime):
    hide_before = now - HIDE_AFTER
    return query.where(
        Item.archived_at.is_(None),
        or_(Item.done.is_(False), Item.done_at.is_(None), Item.done_at >= hide_before),
        or_(
            Item.type != ItemType.APPOINTMENT,
            Item.due_at.is_(None),
            Item.due_at >= hide_before,
        ),
    )


def list_active(item_type: ItemType | None = None, now: datetime | None = None) -> list[Item]:
    now = now or datetime.now()
    with session() as s:
        q = _active_filter(select(Item), now)
        if item_type is not None:
            q = q.where(Item.type == item_type)
        q = q.order_by(Item.done, Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
        return list(s.scalars(q).all())


def list_today(now: datetime | None = None) -> dict[str, list[Item]]:
    """Dashboard data: today's appointments and due/overdue tasks."""
    now = now or datetime.now()
    end_of_day = now.replace(hour=23, minute=59, second=59, microsecond=0)
    with session() as s:
        appointments = list(
            s.scalars(
                _active_filter(select(Item), now)
                .where(Item.type == ItemType.APPOINTMENT, Item.due_at.is_not(None), Item.due_at <= end_of_day)
                .order_by(Item.due_at)
            ).all()
        )
        tasks = list(
            s.scalars(
                _active_filter(select(Item), now)
                .where(
                    Item.type == ItemType.TASK,
                    Item.done.is_(False),
                    Item.due_at.is_not(None),
                    Item.due_at <= end_of_day,
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
                .order_by(Item.due_at)
            ).all()
        )
    return {"appointments": appointments, "tasks": tasks}


def get(item_id: int) -> Item | None:
    with session() as s:
        return s.get(Item, item_id)


def create(
    type: ItemType,
    title: str,
    notes: str | None = None,
    category: str | None = None,
    tags: list[str] | None = None,
    due_at: datetime | None = None,
    end_at: datetime | None = None,
    priority: Priority | None = None,
    recurrence: str | None = None,
    source_capture_id: int | None = None,
) -> Item:
    item = Item(
        type=type,
        title=title.strip(),
        notes=notes,
        category=category,
        tags=tags or [],
        due_at=due_at,
        end_at=end_at,
        priority=priority,
        recurrence=recurrence,
        source_capture_id=source_capture_id,
    )
    with session() as s:
        s.add(item)
        s.flush()
    return item


def update(item_id: int, **fields) -> Item | None:
    with session() as s:
        item = s.get(Item, item_id)
        if item is None:
            return None
        for key, value in fields.items():
            setattr(item, key, value)
        s.flush()
        return item


def set_done(item_id: int, done: bool) -> Item | None:
    return update(item_id, done=done, done_at=datetime.now() if done else None)


def archive(item_id: int) -> Item | None:
    return update(item_id, archived_at=datetime.now())


def delete_permanently(item_id: int) -> None:
    """Real delete — only used when undoing a capture (plan §5)."""
    with session() as s:
        s.query(ItemLink).filter(or_(ItemLink.a_id == item_id, ItemLink.b_id == item_id)).delete()
        item = s.get(Item, item_id)
        if item is not None:
            s.delete(item)


def list_by_category(category: str, now: datetime | None = None) -> list[Item]:
    """Active items in one category, across all types (for the category drill-down)."""
    now = now or datetime.now()
    with session() as s:
        q = _active_filter(select(Item), now).where(Item.category == category)
        q = q.order_by(Item.type, Item.done, Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
        return list(s.scalars(q).all())


def categories_with_counts() -> list[tuple[str, int]]:
    with session() as s:
        rows = s.execute(
            select(Item.category, func.count(Item.id))
            .where(Item.archived_at.is_(None), Item.category.is_not(None))
            .group_by(Item.category)
            .order_by(func.count(Item.id).desc())
        ).all()
    return [(c, n) for c, n in rows]


def links_for(item_id: int) -> list[tuple[ItemLink, Item]]:
    """All links of an item together with the item on the other end."""
    with session() as s:
        links = list(
            s.scalars(select(ItemLink).where(or_(ItemLink.a_id == item_id, ItemLink.b_id == item_id))).all()
        )
        result = []
        for link in links:
            other_id = link.b_id if link.a_id == item_id else link.a_id
            other = s.get(Item, other_id)
            if other is not None:
                result.append((link, other))
    return result
