"""#1639 (the user, 2026-12-09): "die ki-vorschläge waren einfach nicht gut genug und ich habe immer manuell planen
müssen". A draft now hears what the user wants, knows more about each entry, bundles a shop's items into one errand,
estimates how long a step takes, can be revised, accepted at once — and, as an exception, drafted in the cloud."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from conftest import FakeLlmClient

from guppi.db.engine import session
from guppi.db.models import DraftStatus, Item, ItemType, PlanKind
from guppi.llm import openrouter, schemas
from guppi.services import items as items_service
from guppi.services import plan_draft, planner, settings

D = datetime(2027, 1, 4, 9, 0)  # a Monday


def _week():
    return planner.create_plan("KW 1", PlanKind.WEEK, D, D + timedelta(days=6))


def _day():
    start = datetime(2027, 1, 9)
    return planner.create_plan("Samstag", PlanKind.DAY, start, start.replace(hour=23, minute=59))


def _task(title="Aufgabe", **fields):
    return items_service.create(type=ItemType.TASK, title=title, **fields)


def _shop(title, store):
    return items_service.create(type=ItemType.SHOPPING_ITEM, title=title, category=store)


def _draft(plan, client, **queue):
    plan_draft.queue(plan.id, **queue)
    plan_draft.process_one(client)
    return client.calls[0][1] if client.calls else ""


def _answer(ids, steps):
    return FakeLlmClient({"plan_draft": [schemas.plan_draft_result(ids)(steps=steps)]})


# --- the wish -----------------------------------------------------------------------------------------------------


def test_the_wish_reaches_the_model_and_is_kept_with_the_draft():
    plan = _week()
    a = _task("Rad putzen")
    user = _draft(plan, _answer([a.id], []), wish="Samstag raus aufs Rad, nichts von der Arbeit")
    assert "Wish: Samstag raus aufs Rad, nichts von der Arbeit" in user
    assert plan_draft.latest(plan.id).prompt == "Samstag raus aufs Rad, nichts von der Arbeit"


def test_without_a_wish_the_message_says_so():
    plan = _week()
    a = _task()
    assert "Wish: (none)" in _draft(plan, _answer([a.id], []))


# --- what the model knows about an entry -------------------------------------------------------------------------


def test_a_candidate_carries_its_category_tags_and_summary():
    plan = _week()
    a = _task("Grugapark", category="Freizeit", tags=["rad", "draußen"])
    with session() as s:
        row = s.get(Item, a.id)
        row.notes = "Route über die Gruga-Trasse"
        row.summary = "Radtour, halber Tag."
        from guppi.services import summaries

        row.summary_hash = summaries._hash(row)
    user = _draft(plan, _answer([a.id], []))
    line = next(line for line in user.splitlines() if line.startswith(f"{a.id} |"))
    assert "| Freizeit |" in line and "rad, draußen" in line and "Grugapark" in line and "Radtour, halber Tag." in line


# --- a shop is one errand ---------------------------------------------------------------------------------------


def test_a_shops_items_are_one_candidate_and_accepting_it_plans_one_errand():
    plan = _week()
    milk = _shop("Milch", "Rewe")
    cheese = _shop("Käse", "Rewe")
    screws = _shop("Schrauben", "Baumarkt")
    client = _answer([milk.id, screws.id], [{"item": milk.id, "end_date": "2027-01-08", "end_time": "17:00"}])
    user = _draft(plan, client)

    candidates = user.split("Candidates:\n", 1)[1].splitlines()
    rewe = [line for line in candidates if "Rewe" in line]
    assert len(rewe) == 1 and "SHOPPING_LIST" in rewe[0] and "Milch" in rewe[0] and "Käse" in rewe[0]
    assert not any(line.startswith(f"{cheese.id} |") for line in candidates)

    (suggestion,) = planner.plan_tree(plan.id)["suggestions"]
    assert suggestion.title == "Rewe" and suggestion.shopping_list == "Rewe"
    step = planner.accept_suggestion(suggestion.id)
    assert step.type is ItemType.TASK and step.title == "Rewe" and step.parent_id == plan.id
    assert step.due_at == datetime(2027, 1, 8, 17, 0)
    with session() as s:  # the purchases stay on the shopping list
        assert s.get(Item, milk.id).parent_id is None and s.get(Item, cheese.id).done is False


def test_an_errand_whose_shop_was_emptied_meanwhile_is_stale():
    plan = _week()
    milk = _shop("Milch", "Rewe")
    _draft(plan, _answer([milk.id], [{"item": milk.id, "end_date": "2027-01-08"}]))
    (suggestion,) = planner.plan_tree(plan.id)["suggestions"]
    items_service.set_done(milk.id, True)
    with pytest.raises(planner.StaleSuggestion):
        planner.accept_suggestion(suggestion.id)


# --- duration ----------------------------------------------------------------------------------------------------


def test_a_step_with_an_estimated_duration_gets_its_start():
    plan = _day()
    a = _task("Rad putzen")
    _draft(plan, _answer([a.id], [{"item": a.id, "end_date": "2027-01-09", "end_time": "11:30", "minutes": 90}]))
    (suggestion,) = planner.plan_tree(plan.id)["suggestions"]
    assert suggestion.start_at == datetime(2027, 1, 9, 10, 0) and suggestion.due_at == datetime(2027, 1, 9, 11, 30)


# --- revising ----------------------------------------------------------------------------------------------------


def test_a_new_draft_sees_the_open_one_and_replaces_it():
    plan = _week()
    a = _task("Alpha")
    b = _task("Beta")
    _draft(plan, _answer([a.id, b.id], [{"item": a.id, "end_date": "2027-01-05"}]), wish="ruhige Woche")

    client = _answer([a.id, b.id], [{"item": b.id, "end_date": "2027-01-06"}])
    plan_draft.queue(plan.id, revise="Alpha erst Freitag, Beta dazu")
    plan_draft.process_one(client)
    user = client.calls[0][1]

    assert "Current draft:\n- Alpha | " in user
    assert f"{a.id} | TASK" in user  # still a candidate: the model may keep it
    assert "Wish: ruhige Woche\nNachtrag: Alpha erst Freitag, Beta dazu" in user
    (suggestion,) = planner.plan_tree(plan.id)["suggestions"]
    assert suggestion.source_item_id == b.id


def test_a_failed_revision_leaves_the_open_draft_alone():
    plan = _week()
    a = _task("Alpha")
    _draft(plan, _answer([a.id], [{"item": a.id, "end_date": "2027-01-05"}]))
    plan_draft.queue(plan.id, revise="anders")
    plan_draft.process_one(FakeLlmClient({"plan_draft": [RuntimeError("model down")]}))
    assert plan_draft.latest(plan.id).status is DraftStatus.FAILED
    assert [s.source_item_id for s in planner.plan_tree(plan.id)["suggestions"]] == [a.id]


# --- accept all --------------------------------------------------------------------------------------------------


def test_accept_all_takes_every_open_suggestion_and_skips_stale_ones():
    plan = _week()
    a, b, c = _task("A"), _task("B"), _task("C")
    planner.add_suggestions(plan.id, [{"source_item_id": i.id, "due_at": D + timedelta(days=1)} for i in (a, b, c)])
    items_service.set_done(b.id, True)

    assert planner.accept_all(plan.id) == {"accepted": 2, "stale": 1}
    assert planner.plan_tree(plan.id)["suggestions"] == []
    with session() as s:
        assert s.get(Item, a.id).parent_id == plan.id and s.get(Item, c.id).parent_id == plan.id


# --- the cloud, as an exception ----------------------------------------------------------------------------------


class _Cloud:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, 0

    def structured(self, feature, system, user, schema, model):
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer


def test_a_cloud_draft_asks_the_cloud_model(monkeypatch):
    plan = _week()
    a = _task("Alpha")
    cloud = _Cloud(schemas.plan_draft_result([a.id])(steps=[{"item": a.id, "end_date": "2027-01-05"}]))
    settings.set("openrouter_model", "some/model")
    monkeypatch.setattr(openrouter, "client_for_model", lambda model: cloud if model == "some/model" else None)
    local = FakeLlmClient({})

    plan_draft.queue(plan.id, cloud=True)
    plan_draft.process_one(local)

    assert cloud.calls == 1 and local.calls == []
    assert len(planner.plan_tree(plan.id)["suggestions"]) == 1


def test_a_failing_cloud_falls_back_to_the_local_model(monkeypatch):
    plan = _week()
    a = _task("Alpha")
    settings.set("openrouter_model", "some/model")
    monkeypatch.setattr(openrouter, "client_for_model", lambda model: _Cloud(error=RuntimeError("402")))
    local = _answer([a.id], [{"item": a.id, "end_date": "2027-01-05"}])

    plan_draft.queue(plan.id, cloud=True)
    plan_draft.process_one(local)

    assert len(local.calls) == 1 and plan_draft.latest(plan.id).status is DraftStatus.DONE


def test_a_local_draft_never_leaves_the_machine(monkeypatch):
    plan = _week()
    a = _task("Alpha")
    monkeypatch.setattr(openrouter, "client_for_model", lambda model: pytest.fail("the cloud was asked"))
    _draft(plan, _answer([a.id], []))
