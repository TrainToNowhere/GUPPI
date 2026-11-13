"""The planner: plans as trees of ordinary entries.

A plan is a GOAL with a `plan_kind` (a day, week, month or year, or an open
project). Its steps are ordinary entries hanging below it through `parent_id`,
so they show up wherever entries do — the overview, the reminders, the search.
A step's bar in the Gantt chart runs from `start_at` to `due_at`; a milestone
has only `due_at`.

What the model proposes is not an entry yet: it waits in `plan_suggestions`
until it is accepted (see `accept_suggestion`).

SQLite does not enforce the foreign keys in this app, so the rules the schema
declares (a deleted step releases its children, a deleted plan takes its
suggestions and drafts along) are carried out here and in
`items.delete_permanently`.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select, update

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, PlanDraft, PlanKind, PlanSuggestion, Priority


class PlannerError(ValueError):
    """An operation that would leave a plan inconsistent."""


def create_plan(
    title: str,
    plan_kind: PlanKind,
    start_at: datetime,
    due_at: datetime,
    category: str | None = None,
) -> Item:
    title = (title or "").strip()
    if not title:
        raise PlannerError("a plan needs a title")
    if start_at > due_at:
        raise PlannerError("a plan cannot end before it starts")
    item = Item(
        type=ItemType.GOAL,
        title=title,
        category=category,
        tags=[],
        start_at=start_at,
        due_at=due_at,
        plan_kind=plan_kind,
    )
    with session() as s:
        s.add(item)
        s.flush()
    return item


def list_plans() -> list[Item]:
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.plan_kind.is_not(None), Item.archived_at.is_(None))
                .order_by(Item.start_at, Item.id)
            ).all()
        )


def _is_plan(item: Item | None) -> bool:
    return item is not None and item.plan_kind is not None


def plan_tree(plan_id: int) -> dict | None:
    """The plan, its live steps depth-first with their depth, and its suggestions.

    Siblings are ordered by when they happen (start, else due), undated last.
    Suggestions already accepted are kept only as parents of open ones and are
    not shown.
    """
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan):
            return None
        children: dict[int, list[Item]] = {}
        frontier = [plan_id]
        while frontier:
            rows = list(
                s.scalars(
                    select(Item).where(Item.parent_id.in_(frontier), Item.archived_at.is_(None))
                ).all()
            )
            frontier = []
            for row in rows:
                children.setdefault(row.parent_id, []).append(row)
                frontier.append(row.id)
        entries: list[tuple[Item, int]] = []

        def walk(parent: int, depth: int) -> None:
            for child in sorted(children.get(parent, []), key=_when_key):
                entries.append((child, depth))
                walk(child.id, depth + 1)

        walk(plan_id, 1)
        suggestions = list(
            s.scalars(
                select(PlanSuggestion)
                .where(PlanSuggestion.plan_id == plan_id, PlanSuggestion.accepted_item_id.is_(None))
                .order_by(PlanSuggestion.position, PlanSuggestion.id)
            ).all()
        )
        return {"plan": plan, "entries": entries, "suggestions": suggestions}


def _when_key(item: Item) -> tuple:
    when = item.start_at or item.due_at
    return (when is None, when or datetime.min, item.id)


def plan_root(item_id: int) -> Item | None:
    """The plan an entry belongs to, or None. A plan is its own root."""
    with session() as s:
        return _root(s, s.get(Item, item_id))


def _root(s, item: Item | None) -> Item | None:
    seen: set[int] = set()
    while item is not None and item.id not in seen:
        if _is_plan(item):
            return item
        seen.add(item.id)
        item = s.get(Item, item.parent_id) if item.parent_id is not None else None
    return None


def add_entry(
    plan_id: int,
    title: str,
    parent_id: int | None = None,
    start_at: datetime | None = None,
    due_at: datetime | None = None,
    is_milestone: bool = False,
    notes: str | None = None,
    priority: Priority | None = None,
) -> Item:
    title = (title or "").strip()
    if not title:
        raise PlannerError("a step needs a title")
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan):
            raise PlannerError("not a plan")
        parent = plan
        if parent_id is not None and parent_id != plan_id:
            parent = s.get(Item, parent_id)
            root = _root(s, parent)
            if root is None or root.id != plan_id:
                raise PlannerError("the parent is not part of this plan")
        item = Item(
            type=ItemType.TASK,
            title=title,
            notes=notes,
            tags=[],
            parent_id=parent.id,
            start_at=start_at,
            due_at=due_at,
            priority=priority,
            is_milestone=is_milestone,
            category=plan.category,
        )
        normalize_span(item)
        s.add(item)
        s.flush()
        return item


def _check_parent(s, item: Item, parent_id: int) -> None:
    """Refuse a parent that would break the tree. Raises PlannerError.

    A plan is never nested; the parent must be a live plan or a live step of
    one (moving a step into another plan is fine); no loops.
    """
    if _is_plan(item):
        raise PlannerError("a plan cannot be nested in another")
    if parent_id == item.id:
        raise PlannerError("an entry cannot be its own parent")
    parent = s.get(Item, parent_id)
    if parent is None:
        raise PlannerError("unknown parent")
    if parent.archived_at is not None:
        raise PlannerError("the parent is archived")
    if _root(s, parent) is None:
        raise PlannerError("the parent is not part of a plan")
    ancestor, seen = parent, set()
    while ancestor is not None and ancestor.id not in seen:
        if ancestor.id == item.id:
            raise PlannerError("that would make the plan a loop")
        seen.add(ancestor.id)
        ancestor = s.get(Item, ancestor.parent_id) if ancestor.parent_id is not None else None


def set_parent(item_id: int, parent_id: int | None) -> Item:
    with session() as s:
        item = s.get(Item, item_id)
        if item is None:
            raise PlannerError("unknown entry")
        if parent_id is not None:
            _check_parent(s, item, parent_id)
        item.parent_id = parent_id
        s.flush()
        return item


_UNSET = object()


def update_item(item_id: int, **fields) -> Item | None:
    """Change an entry in one transaction, keeping the planner's rules.

    The parent is checked like `set_parent`, a plan keeps a whole period, and
    a due date moved before the start keeps the bar's length. Anything refused
    raises PlannerError and nothing of the change is written. None when the
    entry does not exist.
    """
    parent_id = fields.pop("parent_id", _UNSET)
    with session() as s:
        item = s.get(Item, item_id)
        if item is None:
            return None
        previous_due = item.due_at
        for key, value in fields.items():
            setattr(item, key, value)
        if parent_id is not _UNSET:
            if parent_id is not None:
                _check_parent(s, item, parent_id)
            item.parent_id = parent_id
        if _is_plan(item):
            if item.start_at is None or item.due_at is None:
                raise PlannerError("a plan needs a start and an end")
            if item.start_at > item.due_at:
                raise PlannerError("a plan cannot end before it starts")
        else:
            normalize_span(item, previous_due=previous_due)
        s.flush()
        return item


def set_span(item_id: int, start_at: datetime | None, due_at: datetime | None) -> Item:
    with session() as s:
        item = s.get(Item, item_id)
        if item is None:
            raise PlannerError("unknown entry")
        item.start_at = start_at
        item.due_at = due_at
        normalize_span(item)
        s.flush()
        return item


def detach(item_id: int) -> Item:
    """Take an entry out of its plan. It stays an entry; its children move up."""
    with session() as s:
        item = s.get(Item, item_id)
        if item is None:
            raise PlannerError("unknown entry")
        if _is_plan(item):
            raise PlannerError("a plan cannot be detached from itself")
        s.execute(update(Item).where(Item.parent_id == item_id).values(parent_id=item.parent_id))
        item.parent_id = None
        s.flush()
        return item


def normalize_span(item: Item, previous_due: datetime | None = None) -> None:
    """Keep `start_at <= due_at`; a milestone has no start.

    When the end moved before the start (a recurrence rolled, a sync changed the
    due date), the bar keeps its length if the previous end is known, and
    otherwise shrinks to the end.
    """
    if item.is_milestone:
        item.start_at = None
        return
    if item.start_at is None or item.due_at is None or item.start_at <= item.due_at:
        return
    if previous_due is not None and previous_due >= item.start_at:
        item.start_at = item.due_at - (previous_due - item.start_at)
    else:
        item.start_at = item.due_at


def release(s, item_id: int) -> None:
    """What the foreign keys would do on deleting an entry, in session `s`."""
    s.execute(update(Item).where(Item.parent_id == item_id).values(parent_id=None))
    s.execute(
        update(PlanSuggestion).where(PlanSuggestion.accepted_item_id == item_id).values(accepted_item_id=None)
    )
    s.execute(delete(PlanSuggestion).where(PlanSuggestion.plan_id == item_id))
    s.execute(delete(PlanDraft).where(PlanDraft.plan_id == item_id))


def _next_position(s, plan_id: int) -> int:
    current = s.scalar(select(func.max(PlanSuggestion.position)).where(PlanSuggestion.plan_id == plan_id))
    return (current or 0) + 1


def add_suggestions(plan_id: int, rows: list[dict]) -> list[PlanSuggestion]:
    """Append proposed steps to a plan.

    Each row: `title`, and optionally `notes`, `start_at`, `due_at`,
    `is_milestone`, `priority` and `parent_index` — the index of an earlier row
    in the same call. Rows without a title are skipped.
    """
    with session() as s:
        if not _is_plan(s.get(Item, plan_id)):
            raise PlannerError("not a plan")
        position = _next_position(s, plan_id)
        created: list[PlanSuggestion | None] = []
        for row in rows:
            title = str(row.get("title") or "").strip()
            if not title:
                created.append(None)
                continue
            parent_index = row.get("parent_index")
            parent = (
                created[parent_index]
                if isinstance(parent_index, int) and 0 <= parent_index < len(created)
                else None
            )
            suggestion = PlanSuggestion(
                plan_id=plan_id,
                parent_suggestion_id=parent.id if parent is not None else None,
                title=title,
                notes=row.get("notes"),
                start_at=None if row.get("is_milestone") else row.get("start_at"),
                due_at=row.get("due_at"),
                is_milestone=bool(row.get("is_milestone")),
                priority=row.get("priority"),
                position=position,
            )
            position += 1
            s.add(suggestion)
            s.flush()
            created.append(suggestion)
        return [suggestion for suggestion in created if suggestion is not None]


def accept_suggestion(suggestion_id: int) -> Item:
    """Turn a suggestion into a task of its plan.

    It lands under the entry its parent suggestion became, else under the plan.
    A suggestion whose children are still open is kept (marked accepted) so the
    children find their parent later; otherwise it is deleted.
    """
    with session() as s:
        suggestion = s.get(PlanSuggestion, suggestion_id)
        if suggestion is None or suggestion.accepted_item_id is not None:
            raise PlannerError("unknown suggestion")
        plan = s.get(Item, suggestion.plan_id)
        if not _is_plan(plan):
            raise PlannerError("the plan is gone")
        parent_id = plan.id
        if suggestion.parent_suggestion_id is not None:
            parent = s.get(PlanSuggestion, suggestion.parent_suggestion_id)
            accepted = s.get(Item, parent.accepted_item_id) if parent and parent.accepted_item_id else None
            if accepted is not None and accepted.archived_at is None:
                parent_id = accepted.id
        item = Item(
            type=ItemType.TASK,
            title=suggestion.title,
            notes=suggestion.notes,
            tags=[],
            category=plan.category,
            parent_id=parent_id,
            start_at=suggestion.start_at,
            due_at=suggestion.due_at,
            priority=suggestion.priority,
            is_milestone=suggestion.is_milestone,
        )
        normalize_span(item)
        s.add(item)
        s.flush()
        open_children = s.scalar(
            select(func.count())
            .select_from(PlanSuggestion)
            .where(
                PlanSuggestion.parent_suggestion_id == suggestion.id,
                PlanSuggestion.accepted_item_id.is_(None),
            )
        )
        if open_children:
            suggestion.accepted_item_id = item.id
        else:
            parent_id = suggestion.parent_suggestion_id
            s.delete(suggestion)
            s.flush()
            _prune_kept(s, parent_id)
        s.flush()
        return item


def _prune_kept(s, suggestion_id: int | None) -> None:
    """Drop accepted suggestions kept only for children that are now settled.

    A suggestion accepted while its children were open stays as their parent;
    once the last of them is accepted or rejected it has no job left. Walks up,
    since its own parent may have been kept for it.
    """
    while suggestion_id is not None:
        row = s.get(PlanSuggestion, suggestion_id)
        if row is None or row.accepted_item_id is None:
            return
        children = s.scalar(
            select(func.count()).select_from(PlanSuggestion).where(
                PlanSuggestion.parent_suggestion_id == suggestion_id
            )
        )
        if children:
            return
        suggestion_id = row.parent_suggestion_id
        s.delete(row)
        s.flush()


def reject_suggestion(suggestion_id: int) -> None:
    """Drop a suggestion together with the suggestions below it."""
    with session() as s:
        if s.get(PlanSuggestion, suggestion_id) is None:
            raise PlannerError("unknown suggestion")
        frontier, doomed = [suggestion_id], []
        while frontier:
            doomed.extend(frontier)
            frontier = list(
                s.scalars(
                    select(PlanSuggestion.id).where(PlanSuggestion.parent_suggestion_id.in_(frontier))
                ).all()
            )
        parent_id = s.get(PlanSuggestion, suggestion_id).parent_suggestion_id
        s.execute(delete(PlanSuggestion).where(PlanSuggestion.id.in_(doomed)))
        s.flush()
        _prune_kept(s, parent_id)
