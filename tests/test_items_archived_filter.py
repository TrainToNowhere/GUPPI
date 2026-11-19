"""The archive as a filter of the item list (Offen / Erledigt / Archiv / Alle)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from guppi.web.app import create_app


def _task(client, title):
    return client.post("/api/items", json={"type": "TASK", "title": title}).json()


def _ids(client, **params):
    return [i["id"] for i in client.get("/api/items", params={"type": "TASK", **params}).json()["items"]]


def test_archived_filter_lists_only_archived_entries():
    client = TestClient(create_app())
    keep = _task(client, "Bleibt")
    gone = _task(client, "Weg")
    client.post(f"/api/items/{gone['id']}/archive")
    body = client.get("/api/items", params={"type": "TASK", "filter": "archived"}).json()
    assert [i["id"] for i in body["items"]] == [gone["id"]]
    assert body["counts"]["archived"] == 1
    assert _ids(client, filter="all") == [keep["id"]]


def test_archived_filter_is_newest_archived_first_and_searchable():
    client = TestClient(create_app())
    first = _task(client, "Alpha")
    second = _task(client, "Beta")
    client.post(f"/api/items/{first['id']}/archive")
    client.post(f"/api/items/{second['id']}/archive")
    assert _ids(client, filter="archived") == [second["id"], first["id"]]
    assert _ids(client, filter="archived", query="alp") == [first["id"]]


def test_archived_filter_is_per_type_and_other_filters_unchanged():
    client = TestClient(create_app())
    task = _task(client, "Aufgabe")
    idea = client.post("/api/items", json={"type": "IDEA", "title": "Idee"}).json()
    client.post(f"/api/items/{task['id']}/archive")
    client.post(f"/api/items/{idea['id']}/archive")
    assert _ids(client, filter="archived") == [task["id"]]
    assert _ids(client, filter="open") == []
    assert _ids(client, filter="bogus") == []
