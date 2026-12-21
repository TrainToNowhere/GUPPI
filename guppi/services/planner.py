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

from datetime import datetime, time, timedelta

from sqlalchemy import delete, func, select, update

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, PlanDraft, PlanKind, PlanSuggestion, Priority
from guppi.services import agenda, recurrence


# What goes into a plan without times of its own gets a whole day, from six to six (task 1851).
STEP_DAY_START = time(6)
STEP_LENGTH = timedelta(hours=24)


class PlannerError(ValueError):
    """An operation that would leave a plan inconsistent."""


class StaleSuggestion(PlannerError):
    """A suggestion whose entry is no longer available; the suggestion is gone."""


def kind_for(start_at: datetime, due_at: datetime) -> PlanKind:
    """The kind a period amounts to. Nobody picks it (task 1840); the draft prompt plans a day finer than a month."""
    days = (due_at.date() - start_at.date()).days + 1
    for limit, kind in ((1, PlanKind.DAY), (7, PlanKind.WEEK), (31, PlanKind.MONTH), (366, PlanKind.YEAR)):
        if days <= limit:
            return kind
    return PlanKind.PROJECT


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

    Siblings are ordered by when they happen (start, else due; then the end), undated last.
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
    # The end breaks a tie: everything dropped in starts at the same default hour.
    return (when is None, when or datetime.min, item.due_at or datetime.max, item.id)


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


def default_span(plan: Item) -> tuple[datetime, datetime]:
    """Start and end of a step nobody has timed yet: 06:00 on the plan's first day, for 24 hours.

    The user's rule as it is said: in a plan of one day the step ends on the morning after it."""
    start = datetime.combine(plan.start_at.date(), STEP_DAY_START)
    return start, start + STEP_LENGTH


def _place(item: Item, plan: Item) -> None:
    """Give a step the default span; a milestone is a moment, the span's start."""
    start, end = default_span(plan)
    if item.is_milestone:
        item.start_at, item.due_at = None, start
    else:
        item.start_at, item.due_at = start, end


def attach(plan_id: int, item_id: int) -> Item:
    """Put an existing entry under a plan, on the default span.

    The drop is also a scheduling: whatever dates the entry had, it now stands
    at the beginning of the plan with a start and an end (`default_span`), and
    the user moves its bar from there.
    """
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan) or plan.archived_at is not None:
            raise PlannerError("not a plan")
        item = s.get(Item, item_id)
        if not is_candidate(item):
            raise PlannerError("the entry cannot be added to a plan")
        item.parent_id = plan_id
        _place(item, plan)
        _sync_plan_done(s, plan)
        s.flush()
        return item


def attach_shopping_list(plan_id: int, title: str) -> Item:
    """Put a whole shopping list into a plan as one step named after it.

    The list itself stays in the shopping page; the plan gets a single task
    whose title is the list's category ("Baumarkt"), on the default span. Its
    shopping items are not copied into the plan: the step is the errand, not
    the individual purchases.
    """
    title = (title or "").strip()
    if not title:
        raise PlannerError("a shopping list needs a name")
    with session() as s:
        plan = s.get(Item, plan_id)
        if not _is_plan(plan) or plan.archived_at is not None:
            raise PlannerError("not a plan")
        return _errand(s, plan, title, *default_span(plan))


def _errand(s, plan: Item, title: str, start_at: datetime | None, due_at: datetime | None) -> Item:
    """The step that stands for a whole shopping list: a task named after it, below the plan."""
    item = Item(type=ItemType.TASK, title=title, tags=[], parent_id=plan.id, start_at=start_at, due_at=due_at)
    normalize_span(item)
    s.add(item)
    s.flush()
    _sync_plan_done(s, plan)
    s.flush()
    return item


def shopping_list_of(item: Item) -> str:
    """The list a shopping item stands on: its shop (the category), or the default list."""
    from guppi.i18n import t

    return (item.category or "").strip() or t("shopping.default_list")


def _open_in_list(s, name: str) -> list[Item]:
    rows = s.scalars(select(Item).where(Item.type == ItemType.SHOPPING_ITEM, Item.done.is_(False))).all()
    return [row for row in rows if is_candidate(row) and shopping_list_of(row) == name]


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
            # Put into a plan from the editor: the same rule as a drop, but dates
            # the entry already has are the user's and stay (task 1851).
            if parent_id is not None and item.parent_id != parent_id and not _has_dates(item):
                _place(item, _root(s, s.get(Item, parent_id)))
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
    title is copied from the source. A row with `shopping_list` is the errand
    to that shop (#1639): titled after it, dated by the row, one per shop. Skipped: a source that is not a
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
        lists = set(
            s.scalars(select(PlanSuggestion.shopping_list).where(PlanSuggestion.plan_id == plan_id)).all()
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
            errand = row.get("shopping_list")
            if errand:
                if errand in lists:
                    continue
                lists.add(errand)
            dated = _has_dates(source) and not errand
            suggestion = PlanSuggestion(
                plan_id=plan_id,
                source_item_id=source_id,
                title=errand or source.title,
                start_at=source.start_at if dated else row.get("start_at"),
                due_at=source.due_at if dated else row.get("due_at"),
                position=position,
                shopping_list=errand or None,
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

    An entry that already has a start or due date keeps its dates; otherwise it
    takes the suggestion's, clamped to the plan's period, or the default span
    when the suggestion has none either. When the entry is no longer a candidate
    (done, archived, taken by another plan) the suggestion is deleted and
    `StaleSuggestion` raised. An errand (`shopping_list`) becomes a new task
    named after the shop, as dragging the list in does; it is stale once the
    shop has no open item left.
    """
    with session() as s:
        suggestion = s.get(PlanSuggestion, suggestion_id)
        if suggestion is None:
            raise PlannerError("unknown suggestion")
        plan = s.get(Item, suggestion.plan_id)
        if not _is_plan(plan) or plan.archived_at is not None:
            raise PlannerError("the plan is gone")
        if suggestion.shopping_list:
            stale = not _open_in_list(s, suggestion.shopping_list)
            if not stale:
                start = _clamp(suggestion.start_at, plan.start_at, plan.due_at)
                due = _clamp(suggestion.due_at, plan.start_at, plan.due_at)
                if due is None:
                    start, due = (start, start + STEP_LENGTH) if start else default_span(plan)
                item = _errand(s, plan, suggestion.shopping_list, start, due)
        else:
            item = s.get(Item, suggestion.source_item_id)
            stale = not is_candidate(item)
        if not stale and not suggestion.shopping_list:
            item.parent_id = plan.id
            if not _has_dates(item):
                item.start_at = _clamp(suggestion.start_at, plan.start_at, plan.due_at)
                item.due_at = _clamp(suggestion.due_at, plan.start_at, plan.due_at)
                normalize_span(item)
                if not _has_dates(item):  # none suggested, or only a start, which a milestone does not keep
                    _place(item, plan)
            _sync_plan_done(s, plan)
        s.delete(suggestion)
        s.flush()
    # Raised outside the session block: the session rolls back on an exception,
    # which would undo the delete.
    if stale:
        raise StaleSuggestion("the entry can no longer be added")
    return item


def accept_all(plan_id: int) -> dict:
    """Accept every open suggestion of a plan in its order; a stale one is dropped and counted."""
    with session() as s:
        ids = s.scalars(
            select(PlanSuggestion.id).where(PlanSuggestion.plan_id == plan_id).order_by(PlanSuggestion.position)
        ).all()
    counts = {"accepted": 0, "stale": 0}
    for suggestion_id in ids:
        try:
            accept_suggestion(suggestion_id)
            counts["accepted"] += 1
        except StaleSuggestion:
            counts["stale"] += 1
    return counts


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
        "category": item.category,
        "external_source": item.external_source,
    }
