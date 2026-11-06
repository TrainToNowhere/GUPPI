"""The search with its three states.

The archive is hidden from every list, so a search that cannot find an
archived entry has a hole in it. The search therefore knows three states —
open, closed and archived — and the panel shows them as three chips.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from mindunload.db.models import ItemType
from mindunload.services import items as items_service
from mindunload.web.app import create_app


def _entry(title, item_type=ItemType.TASK, done=False, **kwargs):
    item = items_service.create(type=item_type, title=title, **kwargs)
    if done:
        items_service.set_done(item.id, True)
    return item


def _client():
    return TestClient(create_app())


def test_the_search_finds_an_open_entry():
    _entry("Angebot für Bender")

    with _client() as client:
        data = client.get("/api/search?query=Angebot").json()

    assert [item["title"] for item in data["items"]] == ["Angebot für Bender"]


def test_the_filter_separates_the_three_states():
    open_entry = _entry("Angebot offen")
    done_entry = _entry("Angebot zu", done=True)
    archived_entry = _entry("Angebot archiviert")
    items_service.archive(archived_entry.id)

    with _client() as client:
        opened = client.get("/api/search?query=Angebot&filter=open").json()["items"]
        closed = client.get("/api/search?query=Angebot&filter=done").json()["items"]
        archived = client.get("/api/search?query=Angebot&filter=archived").json()["items"]

    assert [item["id"] for item in opened] == [open_entry.id]
    assert [item["id"] for item in closed] == [done_entry.id]
    assert [item["id"] for item in archived] == [archived_entry.id]


def test_the_search_looks_into_the_notes_and_the_tags():
    _entry("Eintrag", tags=["Angebot"], notes="Der Kunde wartet auf eine Antwort")

    with _client() as client:
        by_tag = client.get("/api/search?query=Angebot").json()["items"]
        by_note = client.get("/api/search?query=wartet").json()["items"]

    assert [item["title"] for item in by_tag] == ["Eintrag"]
    assert [item["title"] for item in by_note] == ["Eintrag"]


def test_an_empty_query_finds_nothing():
    _entry("Eintrag")

    with _client() as client:
        data = client.get("/api/search?query=").json()

    assert data["items"] == []
