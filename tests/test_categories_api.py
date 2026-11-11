"""The category list over HTTP, and the rule that a list type stays on it.

Tasks, ideas, goals and notes are filed under the user's category list or under
none; the editor picks from the list and adds to it through the same API. A
shopping item's list name and an appointment's category stay free text.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from guppi.db.models import CaptureMode, ChatMessage, ItemType
from guppi.db.engine import session
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import taxonomy
from guppi.web.app import create_app


def _client():
    return TestClient(create_app())


def test_the_list_is_served_and_grows():
    client = _client()
    assert len(client.get("/api/categories").json()["categories"]) == 10
    assert client.post("/api/categories", json={"name": "Garten"}).json() == {"category": "Garten"}
    assert "Garten" in client.get("/api/categories").json()["categories"]
    assert client.post("/api/categories", json={"name": "garten"}).json() == {"category": "Garten"}


def test_a_name_without_letters_is_refused():
    assert _client().post("/api/categories", json={"name": "###"}).status_code == 422


def test_a_listed_category_or_none_is_saved_an_unknown_one_refused():
    client = _client()
    item = items_service.create(type=ItemType.TASK, title="a", tags=["a"])
    first = taxonomy.categories()[0]

    assert client.patch(f"/api/items/{item.id}", json={"category": first.lower()}).status_code == 200
    assert items_service.get(item.id).category == first
    assert client.patch(f"/api/items/{item.id}", json={"category": "Stadtwerke"}).status_code == 422
    assert items_service.get(item.id).category == first
    assert client.patch(f"/api/items/{item.id}", json={"category": None}).status_code == 200
    assert items_service.get(item.id).category is None
    assert client.patch(f"/api/items/{item.id}", json={"category": "  "}).status_code == 200
    assert items_service.get(item.id).category is None


def test_an_unchanged_foreign_category_may_stay():
    """An Android import can bring a category that is not on the list; saving
    the title must not fail over a field the user did not touch."""
    item = items_service.create(type=ItemType.NOTE, title="a", category="Android-Liste", tags=["a"])

    response = _client().patch(f"/api/items/{item.id}", json={"category": "Android-Liste", "title": "b"})

    assert response.status_code == 200
    assert items_service.get(item.id).category == "Android-Liste"


def test_a_new_entry_is_checked_too():
    client = _client()
    assert client.post("/api/items", json={"type": "IDEA", "title": "a", "category": "Stadtwerke"}).status_code == 422
    created = client.post("/api/items", json={"type": "IDEA", "title": "a", "category": "ki"}).json()
    assert created["category"] == "KI"


def test_shopping_and_appointments_stay_free_text():
    client = _client()
    item = items_service.create(type=ItemType.SHOPPING_ITEM, title="Milch", category="Edeka", tags=["milch"])
    assert client.patch(f"/api/items/{item.id}", json={"category": "Baumarkt"}).status_code == 200
    assert items_service.get(item.id).category == "Baumarkt"
    created = client.post("/api/items", json={"type": "SHOPPING_ITEM", "title": "Nägel", "category": "Baumarkt"})
    assert created.status_code == 200


def test_a_meeting_draft_is_checked_like_a_note():
    capture = capture_service.enqueue("besprechung", mode=CaptureMode.MEETING)
    with session() as s:
        message = ChatMessage(
            capture_id=capture.id,
            summary_json={"meeting": {"title": "T", "text": "## A\nb", "category": None, "tags": ["a"]}},
        )
        s.add(message)
        s.flush()
        message_id = message.id
    client = _client()

    assert client.post(f"/api/chat/message/{message_id}/draft", json={"category": "Stadtwerke"}).status_code == 422
    assert client.post(f"/api/chat/message/{message_id}/draft", json={"category": "arbeit"}).status_code == 200
    accepted = client.post(f"/api/chat/message/{message_id}/accept", json={}).json()
    assert accepted["item"]["category"] == "Arbeit"


def test_a_category_with_control_characters_is_refused_everywhere():
    """The editor's internal "new category" marker starts with a NUL; whatever
    path it takes, it must never end up stored as a category."""
    client = _client()
    assert client.post("/api/categories", json={"name": "\u0000new"}).status_code == 422
    item = items_service.create(type=ItemType.SHOPPING_ITEM, title="Milch", category="Edeka", tags=["milch"])
    assert client.patch(f"/api/items/{item.id}", json={"category": "\u0000new"}).status_code == 422
    assert items_service.get(item.id).category == "Edeka"
    assert client.post("/api/items", json={"type": "APPOINTMENT", "title": "a", "category": "x\u0007"}).status_code == 422


def test_changing_type_and_category_together_checks_against_the_new_type():
    client = _client()
    item = items_service.create(type=ItemType.SHOPPING_ITEM, title="Nägel", category="Baumarkt", tags=["nägel"])

    refused = client.patch(f"/api/items/{item.id}", json={"type": "TASK", "category": "Stadtwerke"})
    accepted = client.patch(f"/api/items/{item.id}", json={"type": "TASK", "category": "haushalt & wohnen"})

    assert refused.status_code == 422
    assert accepted.status_code == 200
    assert items_service.get(item.id).category == "Haushalt & Wohnen"
