"""The planner's tree: plans, their steps, spans and detaching."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, PlanDraft, PlanKind, PlanSuggestion, Priority
from guppi.services import items as items_service
from guppi.services import planner, recurrence

D = datetime(2027, 1, 4, 9, 0)
SIX_TO_SIX = (datetime(2027, 1, 4, 6, 0), datetime(2027, 1, 5, 6, 0))  # the default span of a step in _plan()


def _plan():
    return planner.create_plan("KW 1", PlanKind.WEEK, D, D + timedelta(days=6))


def _step(plan_id, title, parent_id=None, **fields):
    """A task attached to a plan (below `parent_id` when given), with planner fields set."""
    item = items_service.create(type=ItemType.TASK, title=title)
    planner.attach(plan_id, item.id)
    if parent_id is not None:
        planner.set_parent(item.id, parent_id)
    return planner.update_item(item.id, **fields) if fields else items_service.get(item.id)


def _task(title="t", **fields):
    return items_service.create(type=ItemType.TASK, title=title, **fields)


def test_tree_is_depth_first_and_sorted():
    plan = _plan()
    _step(plan.id, "late", due_at=D + timedelta(days=3))
    early = _step(plan.id, "early", due_at=D + timedelta(days=1))
    _step(plan.id, "child", parent_id=early.id, due_at=D + timedelta(days=1))
    tree = planner.plan_tree(plan.id)
    assert [(item.title, depth) for item, depth in tree["entries"]] == [("early", 1), ("child", 2), ("late", 1)]
    assert tree["plan"].type is ItemType.GOAL
    assert tree["plan"].plan_kind is PlanKind.WEEK


def test_tree_of_a_non_plan_is_none():
    task = items_service.create(type=ItemType.TASK, title="t")
    assert planner.plan_tree(task.id) is None
    assert planner.plan_tree(9999) is None


def test_cycle_is_rejected():
    plan = _plan()
    a = _step(plan.id, "a")
    b = _step(plan.id, "b", parent_id=a.id)
    with pytest.raises(planner.PlannerError):
        planner.set_parent(a.id, b.id)
    with pytest.raises(planner.PlannerError):
        planner.set_parent(a.id, a.id)


def test_set_parent_moves_and_clears():
    plan = _plan()
    a = _step(plan.id, "a")
    b = _step(plan.id, "b")
    assert planner.set_parent(b.id, a.id).parent_id == a.id
    assert planner.set_parent(b.id, None).parent_id is None


def test_detach_hands_children_to_former_parent():
    plan = _plan()
    a = _step(plan.id, "a")
    b = _step(plan.id, "b", parent_id=a.id)
    planner.detach(a.id)
    assert items_service.get(a.id).parent_id is None
    assert items_service.get(b.id).parent_id == plan.id
    assert [item.title for item, _ in planner.plan_tree(plan.id)["entries"]] == ["b"]


def test_span_end_before_start_is_repaired():
    plan = _plan()
    item = _step(plan.id, "x", start_at=D + timedelta(days=2), due_at=D + timedelta(days=4))
    moved = planner.update_item(item.id, start_at=D + timedelta(days=2), due_at=D + timedelta(days=1))
    assert moved.start_at <= moved.due_at


def test_span_moves_both_ends():
    plan = _plan()
    item = _step(plan.id, "x", start_at=D, due_at=D + timedelta(days=1))
    moved = planner.update_item(item.id, start_at=D + timedelta(days=2), due_at=D + timedelta(days=3))
    assert (moved.start_at, moved.due_at) == (D + timedelta(days=2), D + timedelta(days=3))


def test_normalize_shifts_start_by_previous_duration():
    plan = _plan()
    item = _step(plan.id, "x", start_at=D, due_at=D + timedelta(days=2))
    item.due_at = D - timedelta(days=1)
    planner.normalize_span(item, previous_due=D + timedelta(days=2))
    assert item.start_at == D - timedelta(days=3)


def test_normalize_without_previous_due_collapses_to_due():
    plan = _plan()
    item = _step(plan.id, "x", start_at=D, due_at=D + timedelta(days=2))
    item.due_at = D - timedelta(days=1)
    planner.normalize_span(item)
    assert item.start_at == item.due_at


def test_milestone_has_no_start():
    plan = _plan()
    milestone = _step(plan.id, "m", start_at=D, due_at=D, is_milestone=True)
    assert milestone.start_at is None and milestone.is_milestone


def test_archived_entries_are_hidden_and_plans_listed():
    plan = _plan()
    gone = _step(plan.id, "gone")
    items_service.archive(gone.id)
    assert planner.plan_tree(plan.id)["entries"] == []
    assert [p.id for p in planner.list_plans()] == [plan.id]
    items_service.archive(plan.id)
    assert planner.list_plans() == []


def test_plan_needs_ordered_period():
    with pytest.raises(planner.PlannerError):
        planner.create_plan("x", PlanKind.DAY, D, D - timedelta(hours=1))
    with pytest.raises(planner.PlannerError):
        planner.create_plan("   ", PlanKind.DAY, D, D)


def test_the_plan_above_a_step_is_found_through_its_parents():
    plan = _plan()
    a = _step(plan.id, "a")
    b = _step(plan.id, "b", parent_id=a.id)
    assert planner.sync_done(b.id).id == plan.id
    loose = items_service.create(type=ItemType.TASK, title="t")
    assert planner.sync_done(loose.id) is None


def test_deleting_a_step_releases_its_children():
    # SQLite does not enforce the foreign keys here: the delete does it itself.
    plan = _plan()
    a = _step(plan.id, "a")
    b = _step(plan.id, "b", parent_id=a.id)
    items_service.delete_permanently(a.id)
    assert items_service.get(b.id).parent_id is None


def test_deleting_a_plan_keeps_its_steps():
    plan = _plan()
    a = _step(plan.id, "a")
    items_service.delete_permanently(plan.id)
    assert items_service.get(a.id).parent_id is None


def test_candidates_are_open_unplanned_entries_in_order():
    plan = _plan()
    _task("low", priority=Priority.LOW)
    _task("high late", priority=Priority.HIGH, due_at=D + timedelta(days=5))
    _task("high early", priority=Priority.HIGH, due_at=D + timedelta(days=1))
    items_service.create(type=ItemType.IDEA, title="idea")
    items_service.create(type=ItemType.NOTE, title="note")
    items_service.create(type=ItemType.APPOINTMENT, title="appt", due_at=D)
    done = _task("done")
    items_service.set_done(done.id, True)
    archived = _task("archived")
    items_service.archive(archived.id)
    planned = _task("planned")
    planner.attach(plan.id, planned.id)
    assert [i.title for i in planner.candidates()] == ["high early", "high late", "low", "idea"]
    assert [i.title for i in planner.candidates(limit=2)] == ["high early", "high late"]


def test_candidates_of_equal_rank_are_ordered_by_age():
    newer = _task("newer")
    older = _task("older")
    items_service.update(newer.id, created_at=D)
    items_service.update(older.id, created_at=D - timedelta(days=1))
    assert [i.title for i in planner.candidates()] == ["older", "newer"]


def test_is_candidate_refuses_missing_and_nested_entries():
    plan = _plan()
    assert not planner.is_candidate(None)
    assert not planner.is_candidate(plan)
    assert planner.is_candidate(_task())


def test_attach_gives_a_day_from_six_to_six_and_refuses_non_candidates():
    plan, other = _plan(), _plan()
    task = _task("Kartons", due_at=D + timedelta(days=30))
    attached = planner.attach(plan.id, task.id)
    assert attached.parent_id == plan.id
    assert (attached.start_at, attached.due_at) == SIX_TO_SIX
    with pytest.raises(planner.PlannerError):
        planner.attach(other.id, task.id)  # already in a plan
    with pytest.raises(planner.PlannerError):
        planner.attach(plan.id, other.id)  # a plan is no candidate
    with pytest.raises(planner.PlannerError):
        planner.attach(task.id, _task().id)  # target is not a plan
    with pytest.raises(planner.PlannerError):
        planner.attach(plan.id, 9999)  # unknown entry
    archived_plan = _plan()
    items_service.archive(archived_plan.id)
    with pytest.raises(planner.PlannerError):
        planner.attach(archived_plan.id, _task().id)  # the plan is archived


def test_a_milestone_dropped_into_a_plan_stands_at_the_start_of_the_default_span():
    plan = _plan()
    task = _task("Abgabe")
    planner.update_item(task.id, is_milestone=True)
    attached = planner.attach(plan.id, task.id)
    assert (attached.start_at, attached.due_at) == (None, SIX_TO_SIX[0])


def test_choosing_the_plan_in_the_editor_dates_an_undated_entry_only():
    """Task 1851: an entry in a plan has a start, an end and times; dates the user gave stay."""
    plan = _plan()
    undated, dated = _task("Kartons"), _task("Umzug", due_at=D + timedelta(days=2))
    placed = planner.update_item(undated.id, parent_id=plan.id)
    assert (placed.start_at, placed.due_at) == SIX_TO_SIX
    kept = planner.update_item(dated.id, parent_id=plan.id)
    assert (kept.start_at, kept.due_at) == (None, D + timedelta(days=2))


@pytest.mark.parametrize(("days", "kind"), [
    (1, PlanKind.DAY), (2, PlanKind.WEEK), (7, PlanKind.WEEK), (18, PlanKind.MONTH),
    (31, PlanKind.MONTH), (365, PlanKind.YEAR), (400, PlanKind.PROJECT),
])
def test_the_period_decides_the_kind(days, kind):
    start = datetime(2027, 1, 4)
    assert planner.kind_for(start, start + timedelta(days=days) - timedelta(minutes=1)) is kind


def test_attach_shopping_list_adds_one_step_named_after_the_list():
    plan = _plan()
    step = planner.attach_shopping_list(plan.id, "Baumarkt")

    assert step.title == "Baumarkt" and step.parent_id == plan.id
    assert (step.start_at, step.due_at) == SIX_TO_SIX
    assert [(item.title, depth) for item, depth in planner.plan_tree(plan.id)["entries"]] == [("Baumarkt", 1)]
    with pytest.raises(planner.PlannerError):
        planner.attach_shopping_list(plan.id, "   ")


def test_a_plan_is_done_when_every_step_is_done():
    plan = _plan()
    first = _step(plan.id, "first")
    second = _step(plan.id, "second")

    items_service.set_done(first.id, True)
    assert items_service.get(plan.id).done is False

    items_service.set_done(second.id, True)
    done = items_service.get(plan.id)
    assert done.done is True and done.done_at is not None

    items_service.set_done(first.id, False)
    reopened = items_service.get(plan.id)
    assert reopened.done is False and reopened.done_at is None


def test_a_nested_step_keeps_the_plan_open_until_it_is_done():
    plan = _plan()
    parent = _step(plan.id, "parent")
    child = _step(plan.id, "child", parent_id=parent.id)

    items_service.set_done(parent.id, True)
    assert items_service.get(plan.id).done is False
    items_service.set_done(child.id, True)
    assert items_service.get(plan.id).done is True


def test_a_new_step_reopens_a_done_plan_and_an_empty_plan_stays_open():
    plan = _plan()
    assert items_service.get(plan.id).done is False  # no steps: not done
    step = _step(plan.id, "only")
    items_service.set_done(step.id, True)
    assert items_service.get(plan.id).done is True

    _step(plan.id, "later")
    assert items_service.get(plan.id).done is False


def test_archiving_a_plan_releases_its_steps():
    plan = _plan()
    step = _task("step")
    planner.attach(plan.id, step.id)
    child = _task("child")
    planner.attach(plan.id, child.id)
    planner.set_parent(child.id, step.id)
    items_service.archive(plan.id)  # the goals list takes the same path
    assert items_service.get(step.id).parent_id is None
    assert items_service.get(step.id).archived_at is None
    assert items_service.get(child.id).parent_id == step.id
    assert planner.list_plans() == []


def test_archiving_a_plan_drops_its_suggestions_and_drafts():
    plan = _plan()
    source = _task("source")
    with session() as s:
        s.add(PlanSuggestion(plan_id=plan.id, source_item_id=source.id, title="x", position=1))
        s.add(PlanDraft(plan_id=plan.id))
    planner.archive_plan(plan.id)
    with session() as s:
        assert s.scalars(select(PlanSuggestion)).all() == []
        assert s.scalars(select(PlanDraft)).all() == []


def test_archive_plan_refuses_a_non_plan():
    with pytest.raises(planner.PlannerError):
        planner.archive_plan(_task().id)
    with pytest.raises(planner.PlannerError):
        planner.archive_plan(9999)


def test_archiving_a_plain_entry_stays_plain():
    task = _task()
    assert items_service.archive(task.id).archived_at is not None
    assert items_service.archive(9999) is None


def test_appointments_of_the_period_with_series_expanded():
    inside = items_service.create(type=ItemType.APPOINTMENT, title="Zahnarzt",
                                  due_at=D + timedelta(days=1), end_at=D + timedelta(days=1, hours=1))
    items_service.create(type=ItemType.APPOINTMENT, title="vorher", due_at=D - timedelta(days=3))
    gone = items_service.create(type=ItemType.APPOINTMENT, title="weg", due_at=D + timedelta(days=2))
    items_service.archive(gone.id)
    items_service.create(type=ItemType.APPOINTMENT, title="Daily", due_at=D - timedelta(days=10),
                         recurrence="daily:1")
    rows = planner.appointments_between(D, D + timedelta(days=2), now=D)
    assert [r["title"] for r in rows if r["title"] != "Daily"] == ["Zahnarzt"]
    assert len([r for r in rows if r["title"] == "Daily"]) == 3
    assert rows[0]["start_at"] >= D
    assert [r["start_at"] for r in rows] == sorted(r["start_at"] for r in rows)
    zahnarzt = next(r for r in rows if r["title"] == "Zahnarzt")
    assert zahnarzt == {"id": inside.id, "title": "Zahnarzt", "start_at": D + timedelta(days=1),
                        "end_at": D + timedelta(days=1, hours=1), "all_day": False, "category": None,
                        "external_source": None}


def test_a_skipped_occurrence_is_left_out():
    series = items_service.create(type=ItemType.APPOINTMENT, title="Daily",
                                  due_at=D - timedelta(days=10), recurrence="daily:1")
    recurrence.skip_occurrence(series.id, D + timedelta(days=1))
    rows = planner.appointments_between(D, D + timedelta(days=2), now=D)
    assert [r["start_at"] for r in rows] == [D, D + timedelta(days=2)]


def test_an_all_day_appointment_is_flagged():
    day = datetime(2027, 1, 5)
    item = items_service.create(type=ItemType.APPOINTMENT, title="Urlaub", due_at=day)
    with session() as s:
        s.get(Item, item.id).all_day = True
    (row,) = planner.appointments_between(D, D + timedelta(days=2), now=D)
    assert row["all_day"] is True


def test_an_appointment_overlapping_the_edge_counts_and_one_without_due_date_does_not():
    items_service.create(type=ItemType.APPOINTMENT, title="running",
                         due_at=D - timedelta(hours=2), end_at=D + timedelta(hours=1))
    items_service.create(type=ItemType.APPOINTMENT, title="ended",
                         due_at=D - timedelta(hours=2), end_at=D - timedelta(minutes=1))
    items_service.create(type=ItemType.APPOINTMENT, title="undated")
    items_service.create(type=ItemType.TASK, title="task", due_at=D + timedelta(days=1))
    rows = planner.appointments_between(D, D + timedelta(days=2), now=D)
    assert [r["title"] for r in rows] == ["running"]
