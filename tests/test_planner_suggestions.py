"""Suggestions: existing entries the model proposed, until accepted or rejected."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, PlanKind, PlanSuggestion
from guppi.services import items as items_service
from guppi.services import planner

D = datetime(2027, 1, 4, 9, 0)


def _plan():
    return planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=90))


def _task(title="t", **fields):
    return items_service.create(type=ItemType.TASK, title=title, **fields)


def _item_count():
    with session() as s:
        return s.query(Item).count()


def _suggestion_count(plan_id):
    with session() as s:
        return s.query(PlanSuggestion).filter(PlanSuggestion.plan_id == plan_id).count()


def test_accepting_attaches_the_source_and_creates_nothing():
    plan = _plan()
    task = _task("Kartons")
    before = _item_count()
    (suggestion,) = planner.add_suggestions(plan.id, [
        {"source_item_id": task.id, "start_at": D - timedelta(days=9), "due_at": D + timedelta(days=2)}])
    assert suggestion.title == "Kartons"
    item = planner.accept_suggestion(suggestion.id)
    assert item.id == task.id and item.parent_id == plan.id
    assert item.start_at == D and item.due_at == D + timedelta(days=2)   # clamped to the period
    assert _item_count() == before
    assert planner.plan_tree(plan.id)["suggestions"] == []


def test_an_existing_due_date_is_never_overwritten():
    plan = _plan()
    due = D + timedelta(days=40)
    task = _task("Steuer", due_at=due)
    (suggestion,) = planner.add_suggestions(plan.id, [{"source_item_id": task.id, "due_at": D + timedelta(days=1)}])
    item = planner.accept_suggestion(suggestion.id)
    assert item.due_at == due and item.start_at is None


def test_rows_without_a_usable_source_are_skipped():
    plan = _plan()
    task, note = _task(), items_service.create(type=ItemType.NOTE, title="n")
    rows = [{"source_item_id": task.id}, {"source_item_id": task.id}, {"source_item_id": note.id},
            {"source_item_id": 9999}]
    assert len(planner.add_suggestions(plan.id, rows)) == 1
    assert planner.add_suggestions(plan.id, [{"source_item_id": task.id}]) == []   # already suggested


def test_a_stale_suggestion_disappears():
    plan = _plan()
    task = _task()
    (suggestion,) = planner.add_suggestions(plan.id, [{"source_item_id": task.id}])
    items_service.set_done(task.id, True)
    assert planner.plan_tree(plan.id)["suggestions"] == []
    with pytest.raises(planner.StaleSuggestion):
        planner.accept_suggestion(suggestion.id)
    with session() as s:
        assert s.get(PlanSuggestion, suggestion.id) is None      # the delete was committed
    with pytest.raises(planner.PlannerError) as gone:
        planner.accept_suggestion(suggestion.id)
    assert not isinstance(gone.value, planner.StaleSuggestion)


def test_new_suggestions_are_appended():
    plan = _plan()
    first = planner.add_suggestions(plan.id, [{"source_item_id": _task("a").id}])
    second = planner.add_suggestions(plan.id, [{"source_item_id": _task("b").id}])
    assert second[0].position > first[0].position
    assert [s.title for s in planner.plan_tree(plan.id)["suggestions"]] == ["a", "b"]


def test_reject_removes_the_row_and_leaves_the_source():
    plan = _plan()
    task = _task()
    (suggestion,) = planner.add_suggestions(plan.id, [{"source_item_id": task.id}])
    planner.reject_suggestion(suggestion.id)
    assert _suggestion_count(plan.id) == 0
    assert items_service.get(task.id).parent_id is None


def test_unknown_suggestion_and_non_plan():
    with pytest.raises(planner.PlannerError):
        planner.accept_suggestion(9999)
    with pytest.raises(planner.PlannerError):
        planner.reject_suggestion(9999)
    task = _task()
    with pytest.raises(planner.PlannerError):
        planner.add_suggestions(task.id, [{"source_item_id": _task("x").id}])


def test_deleting_the_plan_drops_its_suggestions():
    plan = _plan()
    planner.add_suggestions(plan.id, [{"source_item_id": _task().id}])
    items_service.delete_permanently(plan.id)
    assert _suggestion_count(plan.id) == 0


def test_two_plans_may_suggest_the_same_entry_and_the_second_accept_is_stale():
    first, second = _plan(), _plan()
    task = _task()
    (a,) = planner.add_suggestions(first.id, [{"source_item_id": task.id}])
    (b,) = planner.add_suggestions(second.id, [{"source_item_id": task.id}])
    planner.accept_suggestion(a.id)
    with pytest.raises(planner.StaleSuggestion):
        planner.accept_suggestion(b.id)


def test_accepting_without_dates_takes_the_default_span():
    plan = _plan()
    task = _task()
    (suggestion,) = planner.add_suggestions(plan.id, [{"source_item_id": task.id}])
    item = planner.accept_suggestion(suggestion.id)
    assert (item.start_at, item.due_at) == planner.default_span(plan)


def test_a_milestone_suggested_with_only_a_start_is_still_dated():
    plan = _plan()
    task = _task()
    planner.update_item(task.id, is_milestone=True)
    (suggestion,) = planner.add_suggestions(plan.id, [{"source_item_id": task.id, "start_at": D}])
    item = planner.accept_suggestion(suggestion.id)
    assert (item.start_at, item.due_at) == (None, planner.default_span(plan)[0])


def test_dates_after_the_period_are_clamped_to_its_end():
    plan = _plan()
    task = _task()
    (suggestion,) = planner.add_suggestions(plan.id, [
        {"source_item_id": task.id, "start_at": D + timedelta(days=95), "due_at": D + timedelta(days=99)}])
    item = planner.accept_suggestion(suggestion.id)
    assert item.start_at == item.due_at == D + timedelta(days=90)


def test_a_suggestion_for_a_dated_entry_shows_the_entrys_own_dates():
    plan = _plan()
    due = D + timedelta(days=40)
    task = _task("Steuer", due_at=due)
    (suggestion,) = planner.add_suggestions(plan.id, [
        {"source_item_id": task.id, "start_at": D + timedelta(days=1), "due_at": D + timedelta(days=2)}])
    # The preview is what accepting does: the entry keeps its dates.
    assert suggestion.due_at == due and suggestion.start_at is None


def test_an_existing_start_date_is_never_overwritten():
    plan = _plan()
    start = D + timedelta(days=5)
    task = _task("Anfang")
    planner.update_item(task.id, start_at=start)
    (suggestion,) = planner.add_suggestions(plan.id, [
        {"source_item_id": task.id, "start_at": D + timedelta(days=1), "due_at": D + timedelta(days=2)}])
    assert suggestion.start_at == start and suggestion.due_at is None
    item = planner.accept_suggestion(suggestion.id)
    assert item.start_at == start and item.due_at is None and item.parent_id == plan.id


def test_an_archived_plan_takes_no_suggestions():
    plan = _plan()
    task = _task()
    items_service.archive(plan.id)
    assert planner.add_suggestions(plan.id, [{"source_item_id": task.id}]) == []
    assert _suggestion_count(plan.id) == 0
