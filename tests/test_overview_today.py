"""The overview's day: what came in today and what was finished today."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import ollama_check, voice
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(ollama_check, "check", lambda url, models: ollama_check.OllamaStatus(reachable=True))
    monkeypatch.setattr(ollama_check, "list_models", lambda *a, **k: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


def test_today_lists_what_came_in_and_what_was_finished(client):
    new = items_service.create(type=ItemType.IDEA, title="Neue Idee")
    finished = items_service.create(type=ItemType.TASK, title="Erledigte Aufgabe")
    items_service.set_done(finished.id, True)

    data = client.get("/api/today").json()

    assert {item["title"] for item in data["created_today"]} >= {"Neue Idee", "Erledigte Aufgabe"}
    assert [item["id"] for item in data["done_today"]] == [finished.id]
    assert new.id not in [item["id"] for item in data["done_today"]]


def test_the_search_narrows_the_day_lists(client):
    items_service.create(type=ItemType.IDEA, title="Solaranlage")
    items_service.create(type=ItemType.IDEA, title="Gartenhaus")

    data = client.get("/api/today", params={"query": "Solar"}).json()

    assert [item["title"] for item in data["created_today"]] == ["Solaranlage"]


def test_the_old_overview_fields_are_gone(client):
    data = client.get("/api/today").json()

    assert not {"history", "resurface", "briefing", "plan"} & data.keys()


def test_a_day_without_activity_has_empty_lists():
    from guppi.services import agenda

    assert agenda.today_entries() == {"created": [], "done": []}


def test_subscribed_appointments_do_not_count_as_new():
    subscribed = items_service.create(type=ItemType.APPOINTMENT, title="Aus dem Abo")
    items_service.update(subscribed.id, external_source="ics")

    from guppi.services import agenda

    assert agenda.today_entries()["created"] == []


def test_today_says_whether_there_is_anything_at_all():
    """Review 2026-11-23: the first-start hint read empty tiles as an empty
    app — a database of notes alone has empty tiles too."""
    from fastapi.testclient import TestClient

    from guppi.db.models import ItemType
    from guppi.services import items as items_service
    from guppi.web.app import create_app

    client = TestClient(create_app())
    assert client.get("/api/today").json()["has_entries"] is False

    items_service.create(ItemType.NOTE, "Eine alte Notiz")

    assert client.get("/api/today").json()["has_entries"] is True
