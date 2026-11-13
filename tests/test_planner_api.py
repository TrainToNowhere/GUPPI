"""The planner over HTTP: plans, steps, drafts, suggestions, detaching."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from guppi.db.models import PlanKind
from guppi.services import planner
from guppi.web.app import create_app


def _client():
    return TestClient(create_app())


def _plan(client, kind="WEEK"):
    return client.post("/api/plans", json={
        "title": "KW 1", "plan_kind": kind,
        "start_at": "2027-01-04T00:00", "due_at": "2027-01-10T23:59"}).json()


def test_planner_round_trip():
    client = _client()
    plan = _plan(client)
    assert plan["plan_kind"] == "WEEK" and plan["type"] == "GOAL"
    assert [p["id"] for p in client.get("/api/plans").json()["plans"]] == [plan["id"]]

    entry = client.post(f"/api/plans/{plan['id']}/entries", json={
        "title": "Kartons", "start_at": "2027-01-05T00:00", "due_at": "2027-01-06T23:59"}).json()
    assert entry["parent_id"] == plan["id"] and entry["start_at"] == "2027-01-05T00:00"
    child = client.post(f"/api/plans/{plan['id']}/entries", json={
        "title": "Packband", "parent_id": entry["id"]}).json()

    response = client.post(f"/api/plans/{plan['id']}/draft", json={"prompt": "Umzug"})
    assert response.status_code == 202 and response.json()["status"] == "PENDING"

    body = client.get(f"/api/plans/{plan['id']}").json()
    assert body["plan"]["id"] == plan["id"]
    assert [(e["title"], e["depth"]) for e in body["entries"]] == [("Kartons", 1), ("Packband", 2)]
    assert body["suggestions"] == [] and body["draft"]["status"] == "PENDING"

    detached = client.post(f"/api/items/{entry['id']}/detach").json()
    assert detached["parent_id"] is None
    assert [e["id"] for e in client.get(f"/api/plans/{plan['id']}").json()["entries"]] == [child["id"]]


def test_suggestions_accept_and_reject():
    client = _client()
    plan = _plan(client)
    keep, drop = planner.add_suggestions(plan["id"], [
        {"title": "a", "parent_index": None, "due_at": datetime(2027, 1, 5, 12)},
        {"title": "b", "parent_index": None},
    ])
    suggestions = client.get(f"/api/plans/{plan['id']}").json()["suggestions"]
    assert [s["title"] for s in suggestions] == ["a", "b"]
    assert suggestions[0]["due_at"] == "2027-01-05T12:00"

    accepted = client.post(f"/api/plan-suggestions/{keep.id}/accept").json()
    assert accepted["title"] == "a" and accepted["parent_id"] == plan["id"]
    assert client.delete(f"/api/plan-suggestions/{drop.id}").json() == {"ok": True}
    assert client.get(f"/api/plans/{plan['id']}").json()["suggestions"] == []
    assert client.post(f"/api/plan-suggestions/{drop.id}/accept").status_code == 404
    assert client.delete(f"/api/plan-suggestions/{drop.id}").status_code == 404


def test_patch_moves_span_and_parent_and_rejects_cycle():
    client = _client()
    plan = _plan(client, "PROJECT")
    a = client.post(f"/api/plans/{plan['id']}/entries", json={"title": "a"}).json()
    b = client.post(f"/api/plans/{plan['id']}/entries", json={"title": "b", "parent_id": a["id"]}).json()
    assert client.patch(f"/api/items/{a['id']}", json={"parent_id": b["id"]}).status_code == 400

    moved = client.patch(f"/api/items/{b['id']}", json={
        "start_at": "2027-01-07T00:00", "due_at": "2027-01-06T00:00"}).json()
    assert moved["start_at"] <= moved["due_at"]
    assert client.patch(f"/api/items/{b['id']}", json={"parent_id": plan["id"]}).json()["parent_id"] == plan["id"]
    milestone = client.patch(f"/api/items/{b['id']}", json={"is_milestone": True}).json()
    assert milestone["is_milestone"] is True and milestone["start_at"] is None


def test_errors():
    client = _client()
    assert client.get("/api/plans/9999").status_code == 404
    assert client.post("/api/plans/9999/entries", json={"title": "x"}).status_code == 404
    assert client.post("/api/plans/9999/draft", json={"prompt": "x"}).status_code == 404
    assert client.post("/api/items/9999/detach").status_code == 404
    bad_kind = client.post("/api/plans", json={
        "title": "x", "plan_kind": "DECADE", "start_at": "2027-01-01T00:00", "due_at": "2027-01-02T00:00"})
    assert bad_kind.status_code == 400
    backwards = client.post("/api/plans", json={
        "title": "x", "plan_kind": "DAY", "start_at": "2027-01-02T00:00", "due_at": "2027-01-01T00:00"})
    assert backwards.status_code == 400
    plan = _plan(client)
    assert client.post(f"/api/plans/{plan['id']}/draft", json={"prompt": "  "}).status_code == 400
    assert client.post(f"/api/plans/{plan['id']}/entries", json={"title": ""}).status_code == 400


def test_a_task_is_not_a_plan():
    client = _client()
    task = client.post("/api/items", json={"type": "TASK", "title": "t"}).json()
    assert client.get(f"/api/plans/{task['id']}").status_code == 404


def test_rail_lists_the_planner_after_the_lists():
    keys = [entry["key"] for entry in _client().get("/api/bootstrap").json()["nav"]]
    assert keys[-1] == "nav.planner"
    assert keys.index("nav.planner") > keys.index("nav.wiki")


def test_plan_kind_values_match_the_enum():
    client = _client()
    for kind in PlanKind:
        assert _plan(client, kind.value)["plan_kind"] == kind.value

