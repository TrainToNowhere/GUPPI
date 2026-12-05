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


def test_a_shopping_list_name_stays_free_text():
    client = _client()
    item = items_service.create(type=ItemType.SHOPPING_ITEM, title="Milch", category="Edeka", tags=["milch"])
    assert client.patch(f"/api/items/{item.id}", json={"category": "Baumarkt"}).status_code == 200
    assert items_service.get(item.id).category == "Baumarkt"
    created = client.post("/api/items", json={"type": "SHOPPING_ITEM", "title": "Nägel", "category": "Baumarkt"})
    assert created.status_code == 200


# --- appointments have a list of their own (the user, 2026-12-02) -------------


def test_appointments_have_their_own_list():
    data = _client().get("/api/categories").json()

    assert data["appointment_categories"] == ["Urlaub", "Freizeit", "Arbeit", "Arzt"]
    assert "Urlaub" not in data["categories"]


def test_an_appointment_category_is_added_to_the_appointment_list_only():
    client = _client()

    assert client.post("/api/categories", json={"name": "sport", "kind": "appointment"}).json() == {
        "category": "sport"}
    assert client.post("/api/categories", json={"name": "Urlaub", "kind": "appointment"}).json() == {
        "category": "Urlaub"}
    data = client.get("/api/categories").json()
    assert data["appointment_categories"] == ["Urlaub", "Freizeit", "Arbeit", "Arzt", "sport"]
    assert "sport" not in data["categories"]


def test_an_appointment_is_filed_under_its_list():
    client = _client()
    item = items_service.create(type=ItemType.APPOINTMENT, title="Zahnarzt", tags=["zahnarzt"])

    assert client.patch(f"/api/items/{item.id}", json={"category": "arzt"}).status_code == 200
    assert items_service.get(item.id).category == "Arzt"
    assert client.patch(f"/api/items/{item.id}", json={"category": "Gesundheit"}).status_code == 422
    assert client.post("/api/items", json={"type": "APPOINTMENT", "title": "a", "category": "Party"}).status_code == 422


def test_an_appointment_keeps_an_unchanged_foreign_category():
    # "Kalender" marks the calendar mirrors of the Android import (mail_sync.CALENDAR_CATEGORY).
    item = items_service.create(type=ItemType.APPOINTMENT, title="Daily", category="Kalender", tags=["daily"])

    response = _client().patch(f"/api/items/{item.id}", json={"category": "Kalender", "title": "Daily Team"})

    assert response.status_code == 200
    assert items_service.get(item.id).category == "Kalender"


def test_deleting_an_appointment_category_clears_only_appointments():
    appointment = items_service.create(type=ItemType.APPOINTMENT, title="a", category="Arbeit", tags=["a"])
    note = items_service.create(type=ItemType.NOTE, title="b", category="Arbeit", tags=["b"])

    response = _client().delete("/api/categories/Arbeit", params={"kind": "appointment"})

    assert response.json() == {"categories": ["Urlaub", "Freizeit", "Arzt"]}
    assert items_service.get(appointment.id).category is None
    assert items_service.get(note.id).category == "Arbeit"
    assert "Arbeit" in taxonomy.categories()


def test_an_unknown_kind_of_list_is_refused():
    client = _client()
    assert client.post("/api/categories", json={"name": "x", "kind": "shopping"}).status_code == 422
    assert client.delete("/api/categories/Urlaub", params={"kind": "shopping"}).status_code == 422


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


def test_deleting_a_category_removes_it_and_clears_the_categorised_entries():
    client = _client()
    first = taxonomy.categories()[0]
    other = taxonomy.categories()[1]
    kept = items_service.create(type=ItemType.NOTE, title="a", category=other, tags=["a"])
    ids = [
        items_service.create(type=kind, title="a", category=first, tags=["a"]).id
        for kind in (ItemType.TASK, ItemType.IDEA, ItemType.GOAL, ItemType.NOTE)
    ]
    shopping = items_service.create(type=ItemType.SHOPPING_ITEM, title="Milch", category=first, tags=["milch"])
    appointment = items_service.create(type=ItemType.APPOINTMENT, title="Termin", category=first, tags=["termin"])

    response = client.delete(f"/api/categories/{first.lower()}")

    assert response.status_code == 200
    assert first not in response.json()["categories"]
    assert response.json()["categories"] == client.get("/api/categories").json()["categories"]
    assert len(response.json()["categories"]) == 9
    assert all(items_service.get(item_id).category is None for item_id in ids)
    assert items_service.get(kept.id).category == other
    assert items_service.get(shopping.id).category == first
    assert items_service.get(appointment.id).category == first


def test_deleting_an_unknown_category_is_a_404():
    client = _client()
    assert client.delete("/api/categories/Stadtwerke").status_code == 404
    assert len(client.get("/api/categories").json()["categories"]) == 10


def test_deleting_the_last_category_leaves_an_empty_list():
    """An empty setting means "default list", so an empty list is stored as a
    marker of its own — and adding one afterwards starts a fresh list."""
    client = _client()
    for name in taxonomy.categories():
        assert client.delete(f"/api/categories/{name}").status_code == 200

    assert client.get("/api/categories").json()["categories"] == []
    assert client.post("/api/categories", json={"name": "Garten"}).json() == {"category": "Garten"}
    assert client.get("/api/categories").json()["categories"] == ["Garten"]
