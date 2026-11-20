"""The planner: plans as trees of ordinary entries.

A plan is a GOAL with a `plan_kind` (a day, week, month or year, or an open
project). Its steps are ordinary entries hanging below it through `parent_id`,
so they show up wherever entries do — the overview, the reminders, the search.
A step's bar in the Gantt chart runs from `start_at` to `due_at`; a milestone
has only `due_at`.

What the model proposes is not a new entry: a suggestion points at an
existing one (`source_item_id`) and waits in `plan_suggestions` until it is
accepted, which attaches that entry to the plan (see `accept_suggestion`).

SQLite does not enforce the foreign keys in this app, so the rules the schema
declares (a deleted step releases its children, a deleted plan takes its
suggestions and drafts along) are carried out here and in
`items.delete_permanently`.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, PlanDraft, PlanKind, PlanSuggestion, Priority
from guppi.services import agenda, recurrence


class PlannerError(ValueError):
    """An operation that would leave a plan inconsistent."""


class StaleSuggestion(PlannerError):
    """A suggestion whose entry is no longer available; the suggestion is gone."""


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
    Only suggestions whose entry can still be attached are returned.
    """
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan):
            return None
        children: dict[int, list[Item]] = {}
        frontier = [plan_id]
        visited = {plan_id}  # a loop in the data (a bad import) must not run forever
        while frontier:
            rows = list(
                s.scalars(
                    select(Item).where(Item.parent_id.in_(frontier), Item.archived_at.is_(None))
                ).all()
            )
            frontier = []
            for row in rows:
                if row.id in visited:
                    continue
                visited.add(row.id)
                children.setdefault(row.parent_id, []).append(row)
                frontier.append(row.id)
        entries: list[tuple[Item, int]] = []

        def walk(parent: int, depth: int) -> None:
            for child in sorted(children.get(parent, []), key=_when_key):
                entries.append((child, depth))
                walk(child.id, depth + 1)

        walk(plan_id, 1)
        suggestions = [
            row
            for row in s.scalars(
                select(PlanSuggestion)
                .where(PlanSuggestion.plan_id == plan_id)
                .order_by(PlanSuggestion.position, PlanSuggestion.id)
            ).all()
            if is_candidate(s.get(Item, row.source_item_id))
        ]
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


CANDIDATE_TYPES = (ItemType.TASK, ItemType.IDEA, ItemType.GOAL, ItemType.SHOPPING_ITEM)

_PRIORITY_RANK = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}


def is_candidate(item: Item | None) -> bool:
    """Can this entry be attached to a plan? Open, live, loose and not a plan itself."""
    return (
        item is not None
        and item.type in CANDIDATE_TYPES
        and not item.done
        and item.archived_at is None
        and item.parent_id is None
        and item.plan_kind is None
    )


def _candidate_key(item: Item) -> tuple:
    return (
        _PRIORITY_RANK.get(item.priority, len(_PRIORITY_RANK)),
        item.due_at is None,
        item.due_at or datetime.min,
        item.created_at,
        item.id,
    )


def candidates(limit: int | None = None) -> list[Item]:
    """The entries a plan can be built from, most pressing first.

    Ordered by priority (high to low, none last), then due date (undated last),
    then age.
    """
    with session() as s:
        rows = s.scalars(
            select(Item).where(
                Item.type.in_(CANDIDATE_TYPES),
                Item.done.is_(False),
                Item.archived_at.is_(None),
                Item.parent_id.is_(None),
                Item.plan_kind.is_(None),
            )
        ).all()
    ordered = sorted(rows, key=_candidate_key)
    return ordered if limit is None else ordered[:limit]


def attach(plan_id: int, item_id: int) -> Item:
    """Put an existing entry under a plan, due in the plan's first hour.

    The drop is also a scheduling: the entry's due date moves to the end of the
    plan's first hour (the plan starts at 00:00), so the Gantt bar reaches into
    the plan instead of ending exactly on its left edge. Its start is kept
    unless that would put it after the new due date.
    """
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan) or plan.archived_at is not None:
            raise PlannerError("not a plan")
        item = s.get(Item, item_id)
        if not is_candidate(item):
            raise PlannerError("the entry cannot be added to a plan")
        item.parent_id = plan_id
        item.due_at = plan.start_at + timedelta(hours=1)
        normalize_span(item)
        _sync_plan_done(s, plan)
        s.flush()
        return item


def attach_shopping_list(plan_id: int, title: str) -> Item:
    """Put a whole shopping list into a plan as one step named after it.

    The list itself stays in the shopping page; the plan gets a single task
    whose title is the list's category ("Baumarkt"), scheduled in the plan's
    first hour. Its shopping items are not copied into the plan: the step is
    the errand, not the individual purchases.
    """
    title = (title or "").strip()
    if not title:
        raise PlannerError("a shopping list needs a name")
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan) or plan.archived_at is not None:
            raise PlannerError("not a plan")
        item = Item(
            type=ItemType.TASK,
            title=title,
            tags=[],
            parent_id=plan_id,
            start_at=plan.start_at,
            due_at=plan.start_at + timedelta(hours=1),
        )
        s.add(item)
        s.flush()
        _sync_plan_done(s, plan)
        s.flush()
        return item


def _sync_plan_done(s, plan: Item, now: datetime | None = None) -> Item:
    """Mark a plan done once every live step below it is done (and back)."""
    if not _is_plan(plan) or plan.archived_at is not None:
        return plan
    frontier = [plan.id]
    visited = {plan.id}
    steps: list[Item] = []
    while frontier:
        children = [
            child
            for child in s.scalars(
                select(Item).where(Item.parent_id.in_(frontier), Item.archived_at.is_(None))
            ).all()
            if child.id not in visited
        ]
        visited.update(child.id for child in children)
        frontier = [child.id for child in children]
        steps.extend(children)
    if not steps:
        return plan  # an empty plan is not automatically done
    done = all(step.done for step in steps)
    if done and not plan.done:
        plan.done = True
        plan.done_at = now or datetime.now()
    elif not done and plan.done:
        plan.done = False
        plan.done_at = None
    return plan


def sync_done(item_id: int, now: datetime | None = None) -> Item | None:
    """Bring the plan above an entry in line with its steps' done state."""
    with session() as s:
        item = s.get(Item, item_id)
        if item is None or _is_plan(item):
            return None
        plan = _root(s, item)
        if plan is None:
            return None
        _sync_plan_done(s, plan, now)
        s.flush()
        return plan


def archive_plan(plan_id: int) -> Item:
    """Archive a plan. Its steps stay, loose again; its suggestions and drafts go."""
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan):
            raise PlannerError("not a plan")
        s.execute(update(Item).where(Item.parent_id == plan_id).values(parent_id=None))
        s.execute(delete(PlanSuggestion).where(PlanSuggestion.plan_id == plan_id))
        s.execute(delete(PlanDraft).where(PlanDraft.plan_id == plan_id))
        plan.archived_at = datetime.now()
        s.flush()
        return plan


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
        previous = _root(s, item)
        if parent_id is not None:
            _check_parent(s, item, parent_id)
        item.parent_id = parent_id
        if previous is not None:
            _sync_plan_done(s, previous)
        current = _root(s, item)
        if current is not None and current is not previous:
            _sync_plan_done(s, current)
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
        if _is_plan(item) and fields.get("type", item.type) != item.type:
            raise PlannerError("a plan stays a goal")
        previous_due = item.due_at
        previous_plan = _root(s, item)
        done_changed = "done" in fields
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
            if done_changed or parent_id is not _UNSET:
                if previous_plan is not None:
                    _sync_plan_done(s, previous_plan)
                current = _root(s, item)
                if current is not None and current is not previous_plan:
                    _sync_plan_done(s, current)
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
        plan = _root(s, item)
        s.execute(update(Item).where(Item.parent_id == item_id).values(parent_id=item.parent_id))
        item.parent_id = None
        if plan is not None:
            _sync_plan_done(s, plan)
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
    s.execute(
        delete(PlanSuggestion).where(
            (PlanSuggestion.plan_id == item_id) | (PlanSuggestion.source_item_id == item_id)
        )
    )
    s.execute(delete(PlanDraft).where(PlanDraft.plan_id == item_id))


def _next_position(s, plan_id: int) -> int:
    current = s.scalar(select(func.max(PlanSuggestion.position)).where(PlanSuggestion.plan_id == plan_id))
    return (current or 0) + 1


def add_suggestions(plan_id: int, rows: list[dict]) -> list[PlanSuggestion]:
    """Append proposed entries to a plan.

    Each row: `source_item_id`, and optionally `start_at` and `due_at`. The
    title is copied from the source. Skipped: a source that is not a
    candidate, one this plan already suggests, and an id repeated in the call.
    A source that already has a date is suggested with its own dates, since
    accepting leaves them alone: the preview shows what accepting does.
    An archived plan takes nothing — a draft may finish after its plan went.
    """
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan):
            raise PlannerError("not a plan")
        if plan.archived_at is not None:
            return []
        seen = set(
            s.scalars(select(PlanSuggestion.source_item_id).where(PlanSuggestion.plan_id == plan_id)).all()
        )
        position = _next_position(s, plan_id)
        created: list[PlanSuggestion] = []
        for row in rows:
            source_id = row.get("source_item_id")
            if not isinstance(source_id, int) or source_id in seen:
                continue
            source = s.get(Item, source_id)
            if not is_candidate(source):
                continue
            seen.add(source_id)
            dated = _has_dates(source)
            suggestion = PlanSuggestion(
                plan_id=plan_id,
                source_item_id=source_id,
                title=source.title,
                start_at=source.start_at if dated else row.get("start_at"),
                due_at=source.due_at if dated else row.get("due_at"),
                position=position,
            )
            position += 1
            s.add(suggestion)
            s.flush()
            created.append(suggestion)
        return created


def _clamp(value: datetime | None, low: datetime, high: datetime) -> datetime | None:
    return None if value is None else min(max(value, low), high)


def _has_dates(item: Item) -> bool:
    """An entry the user already dated; a suggestion never changes those dates."""
    return item.start_at is not None or item.due_at is not None


def accept_suggestion(suggestion_id: int) -> Item:
    """Attach the suggested entry to its plan; the suggestion is deleted.

    An entry that already has a start or due date keeps its dates; otherwise
    it takes the suggestion's, clamped to the plan's period. When the entry is no
    longer a candidate (done, archived, taken by another plan) the suggestion
    is deleted and `StaleSuggestion` raised.
    """
    with session() as s:
        suggestion = s.get(PlanSuggestion, suggestion_id)
        if suggestion is None:
            raise PlannerError("unknown suggestion")
        plan = s.get(Item, suggestion.plan_id)
        if not _is_plan(plan) or plan.archived_at is not None:
            raise PlannerError("the plan is gone")
        item = s.get(Item, suggestion.source_item_id)
        stale = not is_candidate(item)
        if not stale:
            item.parent_id = plan.id
            if not _has_dates(item):
                item.start_at = _clamp(suggestion.start_at, plan.start_at, plan.due_at)
                item.due_at = _clamp(suggestion.due_at, plan.start_at, plan.due_at)
                normalize_span(item)
            _sync_plan_done(s, plan)
        s.delete(suggestion)
        s.flush()
    # Raised outside the session block: the session rolls back on an exception,
    # which would undo the delete.
    if stale:
        raise StaleSuggestion("the entry can no longer be added")
    return item


def reject_suggestion(suggestion_id: int) -> None:
    """Drop a suggestion. The entry it pointed at is left alone."""
    with session() as s:
        suggestion = s.get(PlanSuggestion, suggestion_id)
        if suggestion is None:
            raise PlannerError("unknown suggestion")
        s.delete(suggestion)
        s.flush()


def appointments_between(start: datetime, end: datetime, now: datetime | None = None) -> list[dict]:
    """Appointments (series expanded) overlapping [start, end], read-only context.

    Follows the calendar endpoint (`agenda.recurring_until` and
    `recurrence.occurrences_between` for series; single appointments are not
    archived and not an exception), but matches by overlap instead of start.
    Archived ones and skipped occurrences are left out; subscribed (ICS) and
    done appointments are included. `now` pins the series horizon.
    """
    rows: list[dict] = []
    with session() as s:
        singles = s.scalars(
            select(Item).where(
                Item.type == ItemType.APPOINTMENT,
                Item.archived_at.is_(None),
                Item.recurrence.is_(None),
                Item.due_at.is_not(None),
                Item.due_at <= end,
                func.coalesce(Item.end_at, Item.due_at) >= start,
            )
        ).all()
    for item in singles:
        if not recurrence.is_exception(item):
            rows.append(_appointment(item, item.due_at, item.end_at))
    for series in agenda.recurring_until(end, [ItemType.APPOINTMENT]):
        # Widened by the duration, so an occurrence that began before `start`
        # but is still running is found.
        duration = (series.end_at - series.due_at) if series.end_at else timedelta(0)
        for occurrence in recurrence.occurrences_between(series, start - duration, end, now=now):
            if (occurrence.end_at or occurrence.due_at) >= start:
                rows.append(_appointment(series, occurrence.due_at, occurrence.end_at))
    rows.sort(key=lambda row: (row["start_at"], row["id"]))
    return rows


def _appointment(item: Item, start_at: datetime, end_at: datetime | None) -> dict:
    return {
        "id": item.id,
        "title": item.title,
        "start_at": start_at,
        "end_at": end_at,
        "all_day": bool(item.all_day),
        "external_source": item.external_source,
    }
