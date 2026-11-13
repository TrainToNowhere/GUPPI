"""AI plan drafts: steps become clamped, validated suggestions; failures write nothing."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from conftest import FakeLlmClient

from guppi import worker
from guppi.db.models import DraftStatus, ItemType, PlanKind, Priority
from guppi.llm.client import SchemaValidationFailed
from guppi.llm.schemas import PlanDraftResult, PlanStep
from guppi.services import items as items_service
from guppi.services import plan_draft, planner

D = datetime(2027, 1, 4, 9, 0)


def test_draft_writes_clamped_suggestions_with_parents():
    plan = planner.create_plan("KW 1", PlanKind.WEEK, D, D + timedelta(days=6))
    plan_draft.queue(plan.id, "Umzug vorbereiten")
    client = FakeLlmClient({"plan_draft": [PlanDraftResult(steps=[
        PlanStep(title="Kartons", start_date="2026-12-01", end_date="2027-01-05"),
        PlanStep(title="Packen", end_date="2027-01-06", parent=0),
        PlanStep(title="Kaputt", end_date="morgen", parent=5),
    ])]})
    assert plan_draft.process_one(client) is True
    suggestions = planner.plan_tree(plan.id)["suggestions"]
    assert [s.title for s in suggestions] == ["Kartons", "Packen", "Kaputt"]
    assert suggestions[0].start_at >= D
    assert suggestions[1].parent_suggestion_id == suggestions[0].id
    assert suggestions[2].due_at is None and suggestions[2].parent_suggestion_id is None
    assert plan_draft.latest(plan.id).status is DraftStatus.DONE
    feature, user = client.calls[0]
    assert feature == "plan_draft" and "WEEK" in user and "Umzug vorbereiten" in user


def test_end_before_start_and_priority_and_times():
    plan = planner.create_plan("Tag", PlanKind.DAY, D, D.replace(hour=23, minute=59))
    plan_draft.queue(plan.id, "x")
    client = FakeLlmClient({"plan_draft": [PlanDraftResult(steps=[
        PlanStep(title="Block", start_date="2027-01-04", start_time="10:00", end_date="2027-01-04",
                 end_time="09:30", priority="HIGH"),
    ])]})
    plan_draft.process_one(client)
    s = planner.plan_tree(plan.id)["suggestions"][0]
    assert s.start_at == s.due_at == datetime(2027, 1, 4, 9, 30)
    assert s.priority is Priority.HIGH


def test_failed_draft_writes_nothing():
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    plan_draft.queue(plan.id, "x")
    client = FakeLlmClient({"plan_draft": [SchemaValidationFailed("bad")]})
    plan_draft.process_one(client)
    draft = plan_draft.latest(plan.id)
    assert draft.status is DraftStatus.FAILED and "SchemaValidationFailed" in draft.error_message
    assert planner.plan_tree(plan.id)["suggestions"] == []


def test_process_one_idle():
    assert plan_draft.process_one(FakeLlmClient({})) is False


def test_reset_stale_requeues_running_draft():
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    plan_draft.queue(plan.id, "x")
    plan_draft.claim_next()
    assert plan_draft.latest(plan.id).status is DraftStatus.RUNNING
    assert worker.reset_stale() == 1
    assert plan_draft.latest(plan.id).status is DraftStatus.PENDING


def test_queue_rejects_non_plan_and_blank_prompt():
    task = items_service.create(type=ItemType.TASK, title="t")
    with pytest.raises(planner.PlannerError):
        plan_draft.queue(task.id, "x")
    plan = planner.create_plan("P", PlanKind.PROJECT, D, D + timedelta(days=30))
    with pytest.raises(planner.PlannerError):
        plan_draft.queue(plan.id, "   ")


def test_worker_picks_up_draft_when_no_capture_pending():
    plan = planner.create_plan("P", PlanKind.MONTH, D, D + timedelta(days=30))
    plan_draft.queue(plan.id, "x")
    client = FakeLlmClient({"plan_draft": [PlanDraftResult(steps=[PlanStep(title="A", end_date="")])]})
    assert worker.process_one(client) is True
    assert [s.title for s in planner.plan_tree(plan.id)["suggestions"]] == ["A"]
    assert worker.process_one(client) is False
