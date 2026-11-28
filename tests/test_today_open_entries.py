"""The overview's open entries: every closable type, not just tasks."""

from __future__ import annotations

from fastapi.testclient import TestClient

from guppi.web.app import create_app


def _make(client, kind, title, due_at=None):
    body = {"type": kind, "title": title}
    if due_at:
        body["due_at"] = due_at
    return client.post("/api/items", json=body).json()


def test_today_lists_open_entries_of_all_closable_types_only():
    client = TestClient(create_app())
    idea = _make(client, "IDEA", "Idee", "2020-01-01T10:00")
    goal = _make(client, "GOAL", "Ziel", "2030-01-01T10:00")
    shop = _make(client, "SHOPPING_ITEM", "Milch")
    task = _make(client, "TASK", "Aufgabe", "2020-01-02T10:00")
    _make(client, "NOTE", "Notiz", "2020-01-01T10:00")
    _make(client, "APPOINTMENT", "Termin", "2020-01-01T10:00")
    done = _make(client, "GOAL", "Fertig", "2020-01-01T10:00")
    client.post(f"/api/items/{done['id']}/done", json={"done": True})
    gone = _make(client, "IDEA", "Archiviert", "2020-01-01T10:00")
    client.post(f"/api/items/{gone['id']}/archive")

    rows = client.get("/api/today").json()["open_closable"]

    assert {r["id"] for r in rows} == {idea["id"], goal["id"], shop["id"], task["id"]}
    assert "tasks" in client.get("/api/today").json()


def _past_plan():
    from datetime import datetime, timedelta

    from guppi.db.models import PlanKind
    from guppi.services import planner

    start = datetime.now() - timedelta(days=10)
    return planner.create_plan("KW alt", PlanKind.WEEK, start, start + timedelta(days=6))


def test_plan_root_is_not_an_open_entry_but_its_step_is():
    from datetime import datetime, timedelta

    from guppi.db.models import ItemType
    from guppi.services import items as items_service
    from guppi.services import planner

    plan = _past_plan()
    step = items_service.create(ItemType.TASK, "Schritt", due_at=datetime.now() - timedelta(days=5))
    planner.attach(plan.id, step.id)
    client = TestClient(create_app())

    body = client.get("/api/today").json()

    assert {r["id"] for r in body["open_closable"]} == {step.id}


def test_plan_root_never_appears_in_the_selection():
    plan = _past_plan()
    client = TestClient(create_app())

    ids = {r["id"] for r in client.get("/api/selection").json()["items"]}

    assert plan.id not in ids
