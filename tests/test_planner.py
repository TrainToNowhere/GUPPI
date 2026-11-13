"""The planner's tree: plans, their steps, spans and detaching."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.models import ItemType, PlanKind
from guppi.services import items as items_service
from guppi.services import planner

D = datetime(2027, 1, 4, 9, 0)


def _plan():
    return planner.create_plan("KW 1", PlanKind.WEEK, D, D + timedelta(days=6))


def test_tree_is_depth_first_and_sorted():
    plan = _plan()
    planner.add_entry(plan.id, "late", due_at=D + timedelta(days=3))
    early = planner.add_entry(plan.id, "early", due_at=D + timedelta(days=1))
    planner.add_entry(plan.id, "child", parent_id=early.id, due_at=D + timedelta(days=1))
    tree = planner.plan_tree(plan.id)
    assert [(item.title, depth) for item, depth in tree["entries"]] == [("early", 1), ("child", 2), ("late", 1)]
    assert tree["plan"].type is ItemType.GOAL
    assert tree["plan"].plan_kind is PlanKind.WEEK


def test_entry_is_a_task_under_the_plan():
    plan = _plan()
    entry = planner.add_entry(plan.id, "  Kartons  ")
    assert entry.type is ItemType.TASK
    assert entry.parent_id == plan.id
    assert entry.title == "Kartons"


def test_tree_of_a_non_plan_is_none():
    task = items_service.create(type=ItemType.TASK, title="t")
    assert planner.plan_tree(task.id) is None
    assert planner.plan_tree(9999) is None


def test_entry_needs_a_plan_and_a_parent_inside_it():
    task = items_service.create(type=ItemType.TASK, title="t")
    with pytest.raises(planner.PlannerError):
        planner.add_entry(task.id, "x")
    plan, other = _plan(), _plan()
    foreign = planner.add_entry(other.id, "foreign")
    with pytest.raises(planner.PlannerError):
        planner.add_entry(plan.id, "x", parent_id=foreign.id)


def test_cycle_is_rejected():
    plan = _plan()
    a = planner.add_entry(plan.id, "a")
    b = planner.add_entry(plan.id, "b", parent_id=a.id)
    with pytest.raises(planner.PlannerError):
        planner.set_parent(a.id, b.id)
    with pytest.raises(planner.PlannerError):
        planner.set_parent(a.id, a.id)


def test_set_parent_moves_and_clears():
    plan = _plan()
    a = planner.add_entry(plan.id, "a")
    b = planner.add_entry(plan.id, "b")
    assert planner.set_parent(b.id, a.id).parent_id == a.id
    assert planner.set_parent(b.id, None).parent_id is None


def test_detach_hands_children_to_former_parent():
    plan = _plan()
    a = planner.add_entry(plan.id, "a")
    b = planner.add_entry(plan.id, "b", parent_id=a.id)
    planner.detach(a.id)
    assert items_service.get(a.id).parent_id is None
    assert items_service.get(b.id).parent_id == plan.id
    assert [item.title for item, _ in planner.plan_tree(plan.id)["entries"]] == ["b"]


def test_span_end_before_start_is_repaired():
    plan = _plan()
    item = planner.add_entry(plan.id, "x", start_at=D + timedelta(days=2), due_at=D + timedelta(days=4))
    moved = planner.set_span(item.id, D + timedelta(days=2), D + timedelta(days=1))
    assert moved.start_at <= moved.due_at


def test_span_moves_both_ends():
    plan = _plan()
    item = planner.add_entry(plan.id, "x", start_at=D, due_at=D + timedelta(days=1))
    moved = planner.set_span(item.id, D + timedelta(days=2), D + timedelta(days=3))
    assert (moved.start_at, moved.due_at) == (D + timedelta(days=2), D + timedelta(days=3))


def test_normalize_shifts_start_by_previous_duration():
    plan = _plan()
    item = planner.add_entry(plan.id, "x", start_at=D, due_at=D + timedelta(days=2))
    item.due_at = D - timedelta(days=1)
    planner.normalize_span(item, previous_due=D + timedelta(days=2))
    assert item.start_at == D - timedelta(days=3)


def test_normalize_without_previous_due_collapses_to_due():
    plan = _plan()
    item = planner.add_entry(plan.id, "x", start_at=D, due_at=D + timedelta(days=2))
    item.due_at = D - timedelta(days=1)
    planner.normalize_span(item)
    assert item.start_at == item.due_at


def test_milestone_has_no_start():
    plan = _plan()
    milestone = planner.add_entry(plan.id, "m", start_at=D, due_at=D, is_milestone=True)
    assert milestone.start_at is None and milestone.is_milestone


def test_archived_entries_are_hidden_and_plans_listed():
    plan = _plan()
    gone = planner.add_entry(plan.id, "gone")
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


def test_plan_root_walks_up():
    plan = _plan()
    a = planner.add_entry(plan.id, "a")
    b = planner.add_entry(plan.id, "b", parent_id=a.id)
    assert planner.plan_root(b.id).id == plan.id
    assert planner.plan_root(plan.id).id == plan.id
    loose = items_service.create(type=ItemType.TASK, title="t")
    assert planner.plan_root(loose.id) is None


def test_deleting_a_step_releases_its_children():
    # SQLite does not enforce the foreign keys here: the delete does it itself.
    plan = _plan()
    a = planner.add_entry(plan.id, "a")
    b = planner.add_entry(plan.id, "b", parent_id=a.id)
    items_service.delete_permanently(a.id)
    assert items_service.get(b.id).parent_id is None


def test_deleting_a_plan_keeps_its_steps():
    plan = _plan()
    a = planner.add_entry(plan.id, "a")
    items_service.delete_permanently(plan.id)
    assert items_service.get(a.id).parent_id is None
