"""Item CRUD and list queries.

Active lists follow the plan's rules: archived items are always excluded, and
done items / past appointments disappear 24 h after done_at / due_at
(DESKTOP_PLAN.md §5 "Ausblendregel"). Deleting means archiving.

The Ausblendregel is about what still demands attention, which is not the same
question as what happened. The tab lists ask with `keep_done=True` and so keep
every ticked-off entry under "Erledigt" until it is archived; counts, the
dashboard and the reminders keep the 24 h rule.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemLink, ItemType, Priority

HIDE_AFTER = timedelta(hours=24)


def _active_filter(query, now: datetime, keep_done: bool = False):
    hide_before = now - HIDE_AFTER
    query = query.where(
        Item.archived_at.is_(None),
        or_(
            Item.type != ItemType.APPOINTMENT,
            Item.due_at.is_(None),
            Item.due_at >= hide_before,
        ),
    )
    if keep_done:
        return query
    return query.where(
        or_(Item.done.is_(False), Item.done_at.is_(None), Item.done_at >= hide_before)
    )


def list_active(
    item_type: ItemType | None = None,
    now: datetime | None = None,
    keep_done: bool = False,
) -> list[Item]:
    now = now or datetime.now()
    with session() as s:
        q = _active_filter(select(Item), now, keep_done)
        if item_type is not None:
            q = q.where(Item.type == item_type)
        q = q.order_by(Item.done, Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
        return list(s.scalars(q).all())


def list_today(now: datetime | None = None) -> dict[str, list[Item]]:
    """Dashboard data: today's appointments and due/overdue tasks."""
    now = now or datetime.now()
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end_of_day = now.replace(hour=23, minute=59, second=59, microsecond=0)
    with session() as s:
        appointments = list(
            s.scalars(
                _active_filter(select(Item), now)
                .where(
                    Item.type == ItemType.APPOINTMENT,
                    Item.due_at.is_not(None),
                    # Today means today. The 24 h hide rule that keeps a past
                    # appointment in the lists would otherwise put yesterday's
                    # occurrence of a daily entry on the dashboard next to
                    # today's — the same title twice, both showing only a time.
                    Item.due_at >= start_of_day,
                    Item.due_at <= end_of_day,
                )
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
