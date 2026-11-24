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
from sqlalchemy import update as sql_update

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority
from guppi.services import planner, recurrence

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
        return [item for item in s.scalars(q).all() if not recurrence.is_exception(item)]


def list_archived(item_type: ItemType) -> list[Item]:
    """The archived entries of one type, most recently archived first."""
    with session() as s:
        q = (
            select(Item)
            .where(Item.type == item_type, Item.archived_at.is_not(None))
            .order_by(Item.archived_at.desc(), Item.id.desc())
        )
        return [item for item in s.scalars(q).all() if not recurrence.is_exception(item)]


def search_all(item_type: ItemType, query: str) -> list[Item]:
    """Every unarchived entry of one type that matches, not just today's window.

    The list views apply the 24 h hide rule; a search should not. It answers
    "where is that appointment?" across the whole stored history, so a past or
    far-future entry is found just as well as this week's.
    """
    needle = query.strip()
    if not needle:
        return []
    with session() as s:
        rows = s.scalars(
            select(Item)
            .where(Item.archived_at.is_(None), Item.type == item_type)
            .order_by(Item.due_at.is_(None), Item.due_at.desc(), Item.created_at.desc())
        ).all()
    return [item for item in rows if matches(item, needle)]


def search_everywhere(query: str) -> list[Item]:
    """Search every unarchived entry, across every category.

    The compact search window asks one question and expects one answer list;
    it should not make the user pick the category first. Ordering keeps the
    results grouped by type, with dated entries first inside each group.
    """
    needle = query.strip()
    if not needle:
        return []
    with session() as s:
        rows = s.scalars(
            select(Item)
            .where(Item.archived_at.is_(None))
            .order_by(Item.type, Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
        ).all()
    return [item for item in rows if matches(item, needle) and not recurrence.is_exception(item)]


def search_filtered(query: str, status: str = "open", category: str | None = None) -> list[Item]:
    """Search in one of the three states: open, closed or archived.

    The archive is hidden from every other list — so a search that cannot find
    an archived entry is a search with a hole in it. Here the three states are
    filters of their own.

    `category` filters by the area an entry is filed under (case-insensitive);
    with it, an empty query lists the whole area. Searched as a word, a
    category name found up to 5.5 times its entries on a real database.
    """
    needle = query.strip()
    area = (category or "").strip().casefold()
    if not needle and not area:
        return []
    with session() as s:
        rows = list(
            s.scalars(
                select(Item).order_by(
                    Item.archived_at.is_not(None),
                    Item.done,
                    Item.type,
                    Item.due_at.is_(None),
                    Item.due_at,
                    Item.created_at.desc(),
                )
            ).all()
        )
    hits = [
        item
        for item in rows
        if matches(item, needle) and not recurrence.is_exception(item)
        and (not area or (item.category or "").casefold() == area)
    ]
    if status == "archived":
        return [item for item in hits if item.archived_at is not None]
    if status == "done":
        return [item for item in hits if item.done and item.archived_at is None]
    return [item for item in hits if not item.done and item.archived_at is None]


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
                    # No snooze filter: "later" in the reminders answers the
                    # reminder, it does not move the due date.
                )
                .order_by(Item.due_at)
            ).all()
        )
    appointments = [item for item in appointments if not recurrence.is_exception(item)]
    tasks = [item for item in tasks if not recurrence.is_exception(item)]
    return {"appointments": appointments, "tasks": tasks}


CLOSABLE = (ItemType.TASK, ItemType.GOAL, ItemType.SHOPPING_ITEM, ItemType.IDEA)


def list_open_closable() -> list[Item]:
    """Every open entry that can be ticked off: tasks, goals, shopping items, ideas.

    Notes and appointments are never open, due or overdue, and neither are plans:
    a plan is a container, only its steps are entries to tick off. One query feeds the
    overview's due, overdue and priority tiles; the client sorts and groups.
    """
    with session() as s:
        rows = s.scalars(
            select(Item)
            .where(
                Item.type.in_(CLOSABLE),
                Item.done.is_(False),
                Item.archived_at.is_(None),
                Item.plan_kind.is_(None),
            )
            .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
        ).all()
    return [item for item in rows if not recurrence.is_exception(item)]


def matches(item: Item, needle: str) -> bool:
    """Does an entry answer to this search?

    One rule for every list, the week grid and the chat's task query, so a
    search that finds a wiki page in one place finds it in all of them. The
    notes are part of it: a wiki page keeps its whole content there, and a Wiki
    tab you cannot search in is a Wiki tab you browse by hand.
    """
    needle = needle.strip().casefold()
    if not needle:
        return True
    haystack = (item.title, item.category or "", item.notes or "", " ".join(item.tags or []))
    if needle.startswith("#") and len(needle) > 1:
        # "#ki" is the tag, as in the question mode — not the letters, which
        # are in "Kickoff" (measured: text search for a tag found a median 2.1
        # times the tagged entries). The literal "#ki" in a text still counts.
        from guppi.services.taxonomy import slug

        tag = slug(needle)
        return any(slug(t) == tag for t in item.tags or []) or any(needle in part.casefold() for part in haystack)
    return any(needle in part.casefold() for part in haystack)


def any_entry() -> bool:
    with session() as s:
        return s.scalar(select(Item.id).limit(1)) is not None


def get(item_id: int) -> Item | None:
    with session() as s:
        return s.get(Item, item_id)


def titles(item_ids: set[int]) -> dict[int, str]:
    """The current title of each entry that still exists, in one query."""
    if not item_ids:
        return {}
    with session() as s:
        return dict(s.execute(select(Item.id, Item.title).where(Item.id.in_(item_ids))).all())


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
    item = update(item_id, done=done, done_at=datetime.now() if done else None)
    if item is not None:
        planner.sync_done(item_id)
    return item


def archive(item_id: int) -> Item | None:
    item = get(item_id)
    if item is not None and item.plan_kind is not None:
        return planner.archive_plan(item_id)
    archived = update(item_id, archived_at=datetime.now())
    if archived is not None:
        planner.sync_done(item_id)  # a plan whose last open step left is done
    return archived


# What the three answers of the overview's reminders change — and so what their
# undo writes back.
ANSWER_STATE = ("done", "done_at", "archived_at", "snoozed_until", "updated_at")


def answer_state(item: Item) -> dict:
    """The state an answer (done, later, archive) is about to change."""
    return {field: getattr(item, field) for field in ANSWER_STATE}


def restore_answer_state(item_id: int, state: dict) -> bool:
    """Write back exactly what an answer changed, `updated_at` included.

    An undo is the inverse of its action, not a second edit (E4): a topic that
    was asleep must not wake up because a button was hit by mistake. Only the
    fields of `ANSWER_STATE` — nothing else of the entry can be set this way.
    """
    values = {field: state[field] for field in ANSWER_STATE if field in state}
    if set(values) != set(ANSWER_STATE):
        return False
    with session() as s:
        return s.execute(sql_update(Item).where(Item.id == item_id).values(**values)).rowcount == 1


def set_archived_quietly(item_id: int, archived: bool) -> bool:
    """Archive or restore an entry without counting it as an edit.

    Putting a whole topic away and its undo are bookkeeping: `updated_at` keeps
    the moment the entry was last really changed, so the statistics do not
    see activity that never happened. The value is written as itself in the
    UPDATE, which is what stops `onupdate` from replacing it.
    """
    with session() as s:
        result = s.execute(
            sql_update(Item)
            # Only a change of state counts: an entry already archived keeps
            # its date, and restoring a live entry restores nothing.
            .where(Item.id == item_id, Item.archived_at.is_(None) if archived else Item.archived_at.is_not(None))
            .values(archived_at=datetime.now() if archived else None, updated_at=Item.updated_at)
        )
    if not result.rowcount:
        return False
    planner.sync_done(item_id)
    return True


def delete_permanently(item_id: int) -> None:
    """Real delete — only used when undoing a capture (plan §5)."""
    with session() as s:
        item = s.get(Item, item_id)
        if item is not None:
            planner.release(s, item_id)
            s.delete(item)
