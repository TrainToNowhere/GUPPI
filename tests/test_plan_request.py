"""#1639: "plane mein Wochenende" in the chat makes the plan and starts its draft in one step."""

from __future__ import annotations

from datetime import datetime

import pytest

from guppi.db.models import PlanKind
from guppi.services import plan_draft, plan_request, planner

WED = datetime(2026, 12, 9, 10, 17)  # a Wednesday


@pytest.mark.parametrize(
    ("text", "kind", "start", "end"),
    [
        ("plane mein Wochenende", PlanKind.WEEK, datetime(2026, 12, 12), datetime(2026, 12, 13, 23, 59)),
        ("Plan das Wochenende", PlanKind.WEEK, datetime(2026, 12, 12), datetime(2026, 12, 13, 23, 59)),
        ("plane meine Woche", PlanKind.WEEK, datetime(2026, 12, 9, 10, 30), datetime(2026, 12, 13, 23, 59)),
        ("plane die nächste Woche", PlanKind.WEEK, datetime(2026, 12, 14), datetime(2026, 12, 20, 23, 59)),
        ("plane meinen Tag", PlanKind.DAY, datetime(2026, 12, 9, 10, 30), datetime(2026, 12, 9, 23, 59)),
        ("plane heute", PlanKind.DAY, datetime(2026, 12, 9, 10, 30), datetime(2026, 12, 9, 23, 59)),
        ("plane morgen", PlanKind.DAY, datetime(2026, 12, 10), datetime(2026, 12, 10, 23, 59)),
        ("plane meinen Monat", PlanKind.MONTH, datetime(2026, 12, 9, 10, 30), datetime(2026, 12, 31, 23, 59)),
        ("plane den nächsten Monat", PlanKind.MONTH, datetime(2027, 1, 1), datetime(2027, 1, 31, 23, 59)),
        ("plan my weekend", PlanKind.WEEK, datetime(2026, 12, 12), datetime(2026, 12, 13, 23, 59)),
    ],
)
def test_the_period_is_read_from_the_sentence(text, kind, start, end):
    request = plan_request.parse(text, WED)
    assert (request.kind, request.start, request.end) == (kind, start, end)


def test_the_rest_of_the_sentence_is_the_wish():
    request = plan_request.parse("Plane mein Wochenende: Samstag Radtour, Sonntag Haushalt", WED)
    assert request.wish == "Samstag Radtour, Sonntag Haushalt"
    assert plan_request.parse("plane mein Wochenende", WED).wish == ""


def test_on_a_weekend_the_weekend_is_this_one_from_now():
    saturday = datetime(2026, 12, 12, 9, 5)
    request = plan_request.parse("plane mein Wochenende", saturday)
    assert (request.start, request.end) == (datetime(2026, 12, 12, 9, 30), datetime(2026, 12, 13, 23, 59))


def test_on_sunday_my_week_is_the_next_one():
    sunday = datetime(2026, 12, 13, 20, 0)
    request = plan_request.parse("plane meine Woche", sunday)
    assert (request.start, request.end) == (datetime(2026, 12, 14), datetime(2026, 12, 20, 23, 59))


@pytest.mark.parametrize(
    "text",
    ["Wochenende planen", "Urlaub planen für nächste Woche", "plane den Umzug", "planetarium besuchen", "",
     "Was plane ich am Wochenende?"],
)
def test_other_sentences_are_left_alone(text):
    assert plan_request.parse(text, WED) is None


def test_the_answer_makes_the_plan_and_queues_its_draft_with_the_wish():
    message = plan_request.summary(plan_request.parse("plane mein Wochenende, Samstag Rad", WED))

    (plan,) = planner.list_plans()
    assert plan.plan_kind is PlanKind.WEEK and plan.start_at == datetime(2026, 12, 12)
    assert plan.title == "Wochenende 12.–13.12."
    draft = plan_draft.latest(plan.id)
    assert draft.prompt == "Samstag Rad"
    assert "Wochenende 12.–13.12." in message["answer"] and message["created"] == []
    assert message["plan_id"] == plan.id


def test_asked_twice_the_same_plan_is_drafted_again_not_doubled():
    first = plan_request.summary(plan_request.parse("plane mein Wochenende", WED))
    plan_draft.process_one(__import__("conftest").FakeLlmClient({}))  # no candidates: done without a call
    second = plan_request.summary(plan_request.parse("plane mein Wochenende, mehr Rad", WED))
    assert len(planner.list_plans()) == 1 and first["plan_id"] == second["plan_id"]
    assert plan_draft.latest(first["plan_id"]).prompt == "mehr Rad"


def test_while_a_draft_runs_the_answer_says_so():
    plan_request.summary(plan_request.parse("plane mein Wochenende", WED))
    message = plan_request.summary(plan_request.parse("plane mein Wochenende", WED))
    assert len(planner.list_plans()) == 1 and "bereits" in message["answer"]


def test_the_worker_answers_it_without_a_model():
    from conftest import FakeLlmClient

    from guppi import worker
    from guppi.services import capture as capture_service

    capture_service.enqueue("plane meine nächste Woche: viel Rad")
    assert worker.process_one(FakeLlmClient({})) is True  # no parse call: the fake would raise

    (plan,) = planner.list_plans()
    assert plan.plan_kind is PlanKind.WEEK and plan_draft.latest(plan.id).prompt == "viel Rad"
