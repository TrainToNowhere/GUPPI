"""AI plan drafts: the model picks existing entries; failures write nothing."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from conftest import FakeLlmClient
from pydantic import ValidationError

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import DraftStatus, Item, ItemType, PlanKind, PlanSuggestion, Priority
from guppi.llm import schemas
from guppi.llm.client import SchemaValidationFailed
from guppi.services import items as items_service
from guppi.services import plan_draft, planner

D = datetime(2027, 1, 4, 9, 0)


def _item_count() -> int:
    with session() as s:
        return len(s.query(Item).all())


def _week():
    return planner.create_plan("KW 1", PlanKind.WEEK, D, D + timedelta(days=6))


def _task(title="Aufgabe", **fields):
    return items_service.create(type=ItemType.TASK, title=title, **fields)


def test_draft_suggests_only_existing_entries():
    plan = _week()
    kartons = items_service.create(type=ItemType.TASK, title="Kartons", priority=Priority.HIGH)
    milch = items_service.create(type=ItemType.SHOPPING_ITEM, title="Milch")
    fixed = items_service.create(type=ItemType.TASK, title="Vorab")
    planner.attach(plan.id, fixed.id)
    items_service.create(type=ItemType.APPOINTMENT, title="Zahnarzt", due_at=D + timedelta(days=1))
    plan_draft.queue(plan.id)
    Result = schemas.plan_draft_result([kartons.id, milch.id])
    client = FakeLlmClient({"plan_draft": [Result(steps=[
        {"item": kartons.id, "start_date": "2026-12-01", "end_date": "2027-01-05"},
        {"item": kartons.id, "end_date": "2027-01-06"},
    ])]})
    before = _item_count()
    assert plan_draft.process_one(client) is True
    (suggestion,) = planner.plan_tree(plan.id)["suggestions"]
    assert suggestion.source_item_id == kartons.id and suggestion.start_at >= D
    assert _item_count() == before
    _feature, user = client.calls[0]
    assert "Vorab" in user and "Zahnarzt" in user and "Milch" in user and "HIGH" in user
    assert plan_draft.latest(plan.id).status is DraftStatus.DONE


def test_schema_refuses_ids_outside_the_candidates():
    Result = schemas.plan_draft_result([1, 2])
    with pytest.raises(ValidationError):
        Result(steps=[{"item": 3, "end_date": "2027-01-05"}])


def test_schema_needs_candidates_and_is_reused():
    with pytest.raises(ValueError):
        schemas.plan_draft_result([])
    assert schemas.plan_draft_result([2, 1]) is schemas.plan_draft_result([1, 2, 2])


def test_no_candidates_means_no_model_call():
    plan = _week()
    plan_draft.queue(plan.id)
    client = FakeLlmClient({})
    assert plan_draft.process_one(client) is True
    assert client.calls == [] and plan_draft.latest(plan.id).status is DraftStatus.DONE


def test_candidate_cap_keeps_the_first_in_sort_order(monkeypatch):
    plan = _week()
    _task("Wichtig", priority=Priority.HIGH)
    _task("Egal", priority=Priority.LOW)
    monkeypatch.setattr(plan_draft, "MAX_CANDIDATES", 1)
    plan_draft.queue(plan.id)
    client = FakeLlmClient({"plan_draft": []})
    # the fake raises on an empty queue; the message was still recorded
    plan_draft.process_one(client)
    _feature, user = client.calls[0]
    assert "Wichtig" in user and "Egal" not in user


def test_message_layout():
    plan = _week()
    a = _task("Alpha", priority=Priority.HIGH, due_at=D + timedelta(days=2))
    b = _task("Beta")
    step = _task("Vorab")
    planner.attach(plan.id, step.id)
    items_service.create(type=ItemType.APPOINTMENT, title="Zahnarzt", due_at=D + timedelta(days=1))
    plan_draft.queue(plan.id)
    client = FakeLlmClient({"plan_draft": [schemas.plan_draft_result([a.id, b.id])(steps=[])]})
    plan_draft.process_one(client)
    user = client.calls[0][1]
    assert "Plan kind: WEEK" in user and "Plan title: KW 1" in user
    assert "Steps already in the plan:\n- Vorab" in user
    assert "Appointments (busy):\n- Zahnarzt" in user
    assert f"Candidates:\n{a.id} | TASK | HIGH | 2027-01-06" in user
    assert user.index("Alpha") < user.index("Beta")
    assert f"{b.id} | TASK | - | -" in user


def test_open_suggestions_stay_candidates_of_the_next_draft():
    """#1639: a new draft revises the open one (test_plan_draft_wishes.py) — so it may keep what was suggested."""
    plan = _week()
    a = _task("Alpha")
    b = _task("Beta")
    planner.add_suggestions(plan.id, [{"source_item_id": a.id}])
    plan_draft.queue(plan.id)
    client = FakeLlmClient({"plan_draft": [schemas.plan_draft_result([a.id, b.id])(steps=[])]})
    plan_draft.process_one(client)
    user = client.calls[0][1]
    assert "Beta" in user and f"{a.id} | TASK" in user and "Current draft:\n- Alpha" in user


def test_unknown_and_repeated_ids_and_bad_dates_are_dropped_in_code():
    plan = _week()
    a = _task("Alpha")
    b = _task("Beta")
    plan_draft.queue(plan.id)
    Result = schemas.plan_draft_result([a.id, b.id])
    # model_construct skips the grammar, as a model that left it would
    ghost = Result.model_fields["steps"].annotation.__args__[0].model_construct(item=99999, end_date="2027-01-05")
    client = FakeLlmClient({"plan_draft": [Result(steps=[
        ghost,
        {"item": a.id, "end_date": "2027-01-05"},
        {"item": a.id, "end_date": "2027-01-06"},
        {"item": b.id, "end_date": "morgen"},
    ])]})
    plan_draft.process_one(client)
    rows = planner.plan_tree(plan.id)["suggestions"]
    assert [r.source_item_id for r in rows] == [a.id, b.id]
    assert rows[1].due_at is None


def test_times_clamping_and_end_before_start():
    plan = planner.create_plan("Tag", PlanKind.DAY, D, D.replace(hour=23, minute=59))
    a = _task("Block")
    plan_draft.queue(plan.id)
    Result = schemas.plan_draft_result([a.id])
    client = FakeLlmClient({"plan_draft": [Result(steps=[
        {"item": a.id, "start_date": "2027-01-04", "start_time": "10:00",
         "end_date": "2027-01-04", "end_time": "09:30"},
    ])]})
    plan_draft.process_one(client)
    s = planner.plan_tree(plan.id)["suggestions"][0]
    assert s.start_at == s.due_at == datetime(2027, 1, 4, 9, 30)


def test_step_count_is_capped(monkeypatch):
    plan = _week()
    ids = [_task(f"T{i}").id for i in range(3)]
    monkeypatch.setattr(plan_draft, "MAX_STEPS", 2)
    plan_draft.queue(plan.id)
    Result = schemas.plan_draft_result(ids)
    client = FakeLlmClient({"plan_draft": [Result(steps=[{"item": i, "end_date": "2027-01-05"} for i in ids])]})
    plan_draft.process_one(client)
    assert len(planner.plan_tree(plan.id)["suggestions"]) == 2


def test_failed_draft_writes_nothing():
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    _task()
    plan_draft.queue(plan.id)
    client = FakeLlmClient({"plan_draft": [SchemaValidationFailed("bad")]})
    plan_draft.process_one(client)
    draft = plan_draft.latest(plan.id)
    assert draft.status is DraftStatus.FAILED and "SchemaValidationFailed" in draft.error_message
    assert planner.plan_tree(plan.id)["suggestions"] == []


def test_process_one_idle():
    assert plan_draft.process_one(FakeLlmClient({})) is False


def test_reset_stale_requeues_running_draft():
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    plan_draft.queue(plan.id)
    plan_draft.claim_next()
    assert plan_draft.latest(plan.id).status is DraftStatus.RUNNING
    assert worker.reset_stale() == 1
    assert plan_draft.latest(plan.id).status is DraftStatus.PENDING


def test_queue_rejects_non_plan():
    task = items_service.create(type=ItemType.TASK, title="t")
    with pytest.raises(planner.PlannerError):
        plan_draft.queue(task.id)


def test_queue_rejects_an_archived_plan():
    plan = planner.create_plan("P", PlanKind.MONTH, D, D + timedelta(days=30))
    items_service.archive(plan.id)
    with pytest.raises(planner.PlannerError):
        plan_draft.queue(plan.id)


def test_worker_picks_up_draft_when_no_capture_pending():
    plan = planner.create_plan("P", PlanKind.MONTH, D, D + timedelta(days=30))
    a = _task("A")
    plan_draft.queue(plan.id)
    Result = schemas.plan_draft_result([a.id])
    client = FakeLlmClient({"plan_draft": [Result(steps=[{"item": a.id, "end_date": ""}])]})
    assert worker.process_one(client) is True
    assert [s.source_item_id for s in planner.plan_tree(plan.id)["suggestions"]] == [a.id]
    assert worker.process_one(client) is False


def test_one_draft_at_a_time():
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    plan_draft.queue(plan.id)
    with pytest.raises(plan_draft.DraftBusy):
        plan_draft.queue(plan.id)
    plan_draft.claim_next()
    with pytest.raises(plan_draft.DraftBusy):
        plan_draft.queue(plan.id)
    plan_draft.process_one(FakeLlmClient({}))  # nothing pending: no call
    other = planner.create_plan("Q", PlanKind.PROJECT, D, D + timedelta(days=30))
    assert plan_draft.queue(other.id).status is DraftStatus.PENDING


def test_plan_deleted_while_drafting_does_not_crash(monkeypatch):
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    plan_draft.queue(plan.id)

    def delete_plan_meanwhile(client, draft_id, now=None):
        items_service.delete_permanently(plan.id)  # takes the draft row along
        raise planner.PlannerError("not a plan")

    monkeypatch.setattr(plan_draft, "run", delete_plan_meanwhile)
    assert plan_draft.process_one(FakeLlmClient({})) is True
    assert plan_draft.latest(plan.id) is None


def test_entries_due_after_the_period_are_not_offered_but_overdue_ones_are():
    plan = _week()
    late = _task("Zu spaet", due_at=D + timedelta(days=7))
    overdue = _task("Ueberfaellig", due_at=D - timedelta(days=3))
    inside = _task("Passt", due_at=D + timedelta(days=2))
    plan_draft.queue(plan.id)
    client = FakeLlmClient({"plan_draft": [schemas.plan_draft_result([overdue.id, inside.id])(steps=[])]})
    plan_draft.process_one(client)
    user = client.calls[0][1]
    assert "Ueberfaellig" in user and "Passt" in user
    assert "Zu spaet" not in user and f"{late.id} | TASK" not in user


def test_appointments_and_existing_steps_in_the_message_are_capped(monkeypatch):
    monkeypatch.setattr(plan_draft, "MAX_APPOINTMENT_LINES", 2)
    monkeypatch.setattr(plan_draft, "MAX_STEP_LINES", 1)
    plan = _week()
    for n in range(4):
        items_service.create(type=ItemType.APPOINTMENT, title=f"Termin {n}", due_at=D + timedelta(days=1, hours=n))
    for n in range(3):
        step = _task(f"Schritt {n}")
        planner.attach(plan.id, step.id)
    candidate = _task("Kandidat")
    plan_draft.queue(plan.id)
    client = FakeLlmClient({"plan_draft": [schemas.plan_draft_result([candidate.id])(steps=[])]})
    plan_draft.process_one(client)
    user = client.calls[0][1]
    assert "Termin 0" in user and "Termin 1" in user and "Termin 2" not in user
    assert "(+2 more appointments)" in user
    assert user.count("- Schritt") == 1 and "(+2 more steps)" in user


def test_a_draft_finishing_after_the_plan_was_archived_writes_nothing():
    plan = _week()
    candidate = _task("Kandidat")
    items_service.archive(plan.id)
    assert planner.add_suggestions(plan.id, [{"source_item_id": candidate.id}]) == []
    with session() as s:
        assert s.query(PlanSuggestion).filter(PlanSuggestion.plan_id == plan.id).count() == 0
