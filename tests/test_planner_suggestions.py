"""Suggestions: what the model proposed, until it is accepted or rejected."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.models import ItemType, PlanKind, Priority
from guppi.services import items as items_service
from guppi.services import planner

D = datetime(2027, 1, 4, 9, 0)


def _plan():
    return planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=90))


def test_accept_builds_tree_and_reject_removes():
    plan = _plan()
    phase, task, other = planner.add_suggestions(plan.id, [
        {"title": "Phase 1", "parent_index": None, "due_at": D + timedelta(days=30)},
        {"title": "Schuhe kaufen", "parent_index": 0, "due_at": D + timedelta(days=2), "priority": Priority.HIGH},
        {"title": "Weg", "parent_index": None},
    ])
    phase_item = planner.accept_suggestion(phase.id)
    task_item = planner.accept_suggestion(task.id)
    assert phase_item.parent_id == plan.id
    assert task_item.parent_id == phase_item.id
    assert task_item.type is ItemType.TASK and task_item.priority is Priority.HIGH
    assert task_item.due_at == D + timedelta(days=2)
    planner.reject_suggestion(other.id)
    assert planner.plan_tree(plan.id)["suggestions"] == []
    assert [(i.title, d) for i, d in planner.plan_tree(plan.id)["entries"]] == [("Phase 1", 1), ("Schuhe kaufen", 2)]


def test_child_accepted_before_its_parent_lands_under_the_plan():
    plan = _plan()
    _parent, child = planner.add_suggestions(plan.id, [
        {"title": "a", "parent_index": None}, {"title": "b", "parent_index": 0}])
    assert planner.accept_suggestion(child.id).parent_id == plan.id


def test_accepted_parent_with_open_children_is_hidden_but_kept():
    plan = _plan()
    parent, child = planner.add_suggestions(plan.id, [
        {"title": "a", "parent_index": None}, {"title": "b", "parent_index": 0}])
    planner.accept_suggestion(parent.id)
    assert [s.id for s in planner.plan_tree(plan.id)["suggestions"]] == [child.id]


def test_new_suggestions_are_appended():
    plan = _plan()
    first = planner.add_suggestions(plan.id, [{"title": "a", "parent_index": None}])
    second = planner.add_suggestions(plan.id, [{"title": "b", "parent_index": None}])
    assert second[0].position > first[0].position


def test_reject_removes_children():
    plan = _plan()
    parent, _child = planner.add_suggestions(plan.id, [
        {"title": "a", "parent_index": None}, {"title": "b", "parent_index": 0}])
    planner.reject_suggestion(parent.id)
    assert planner.plan_tree(plan.id)["suggestions"] == []


def test_milestone_suggestion_becomes_a_milestone():
    plan = _plan()
    (milestone,) = planner.add_suggestions(plan.id, [
        {"title": "Lauf", "parent_index": None, "start_at": D, "due_at": D + timedelta(days=60), "is_milestone": True}])
    item = planner.accept_suggestion(milestone.id)
    assert item.is_milestone and item.start_at is None


def test_unknown_suggestion_and_non_plan():
    with pytest.raises(planner.PlannerError):
        planner.accept_suggestion(9999)
    with pytest.raises(planner.PlannerError):
        planner.reject_suggestion(9999)
    task = items_service.create(type=ItemType.TASK, title="t")
    with pytest.raises(planner.PlannerError):
        planner.add_suggestions(task.id, [{"title": "x", "parent_index": None}])


def test_deleting_the_plan_drops_its_suggestions():
    plan = _plan()
    planner.add_suggestions(plan.id, [{"title": "a", "parent_index": None}])
    items_service.delete_permanently(plan.id)
    with pytest.raises(planner.PlannerError):
        planner.accept_suggestion(1)


def _rows(plan_id):
    from guppi.db.engine import session
    from guppi.db.models import PlanSuggestion

    with session() as s:
        return s.query(PlanSuggestion).filter(PlanSuggestion.plan_id == plan_id).count()


def test_kept_parent_goes_once_its_children_are_settled():
    plan = _plan()
    grand, parent, child = planner.add_suggestions(plan.id, [
        {"title": "a", "parent_index": None}, {"title": "b", "parent_index": 0}, {"title": "c", "parent_index": 1}])
    planner.accept_suggestion(grand.id)
    planner.accept_suggestion(parent.id)
    assert _rows(plan.id) == 3  # both kept for the open child
    planner.accept_suggestion(child.id)
    assert _rows(plan.id) == 0


def test_kept_parent_goes_when_its_last_child_is_rejected():
    plan = _plan()
    parent, child = planner.add_suggestions(plan.id, [
        {"title": "a", "parent_index": None}, {"title": "b", "parent_index": 0}])
    planner.accept_suggestion(parent.id)
    planner.reject_suggestion(child.id)
    assert _rows(plan.id) == 0

