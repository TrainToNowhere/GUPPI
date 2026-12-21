"""The search with its three states.

The archive is hidden from every list, so a search that cannot find an
archived entry has a hole in it. The search therefore knows three states —
open, closed and archived — and the panel shows them as three chips.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.web.app import create_app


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


# --- "#tag" finds the topic, not the letters ------------------------------
# Measured on a real database (2026-11-23): searching one of the 40 most used
# tags as text returned a median 2.1 times as many entries as carry the tag
# (up to 8.4 times: "ki" is in "Kickoff"). "#ki" now means the tag, as it
# already does in the question mode.


def test_a_hash_searches_the_tag_only():
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    tagged = items_service.create(ItemType.TASK, "Modell testen", tags=["KI"])
    items_service.create(ItemType.TASK, "Kickoff vorbereiten", tags=["meeting"])
    items_service.create(ItemType.NOTE, "Notiz", notes="ki steht hier im Text")

    hits = items_service.search_filtered("#ki", "open")

    assert [item.id for item in hits] == [tagged.id]


def test_a_hash_written_in_the_text_is_still_found():
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    item = items_service.create(ItemType.TASK, "Ticket #42 prüfen")

    assert items_service.matches(item, "#42")
    assert items_service.matches(item, "#")  # a lone "#" is plain text


# --- an area is a filter, not a word ----------------------------------------
# Measured on a real database: searching a category name as text returned up to
# 5.5 times the entries filed in it. An area click filters by the category.


def test_the_search_filters_by_category():
    from fastapi.testclient import TestClient

    from guppi.db.models import ItemType
    from guppi.services import items as items_service
    from guppi.web.app import create_app

    filed = items_service.create(ItemType.TASK, "Modell testen", category="KI")
    items_service.create(ItemType.TASK, "Kickoff KI-Projekt", category="Arbeit")
    client = TestClient(create_app())

    everything = client.get("/api/search", params={"category": "ki"}).json()["items"]
    narrowed = client.get("/api/search", params={"category": "KI", "query": "kickoff"}).json()["items"]

    assert [item["id"] for item in everything] == [filed.id]
    assert narrowed == []


# --- several words (2026-11-27, E113) -----------------------------------------
# The query was one substring: "Müller Rechnung" did not find "Rechnung Müller", and
# "Bender Angebot" not "Angebot für Bender". Now every word must stand somewhere.


def _titles(query):
    with _client() as client:
        return sorted(item["title"] for item in client.get(f"/api/search?query={query}").json()["items"])


def test_the_words_of_a_query_may_come_in_any_order():
    _entry("Rechnung Müller schreiben")
    _entry("Rechnung Meier schreiben")

    assert _titles("Müller Rechnung") == ["Rechnung Müller schreiben"]


def test_the_words_may_stand_in_different_fields():
    _entry("Angebot kalkulieren", notes="für die Stadtwerke")

    assert _titles("Stadtwerke Angebot") == ["Angebot kalkulieren"]


def test_a_word_that_stands_nowhere_finds_nothing():
    _entry("Rechnung Müller schreiben")

    assert _titles("Rechnung Schulz") == []


def test_a_tag_and_a_word_together():
    _entry("Angebot kalkulieren", tags=["kunde"])
    _entry("Angebot lesen")

    assert _titles("%23kunde Angebot") == ["Angebot kalkulieren"]


def test_a_hash_and_a_number_finds_that_entry_in_any_state():
    """The user, 09.12.2026: Lot writes "#1649", and nothing in the app showed an entry's id.
    "#<id>" finds the entry itself — closed or archived too, since the id names exactly one."""
    named = _entry("Hecke schneiden", done=True)
    mentions = _entry("Gartenplan", notes=f"siehe #{named.id}")

    with _client() as client:
        found = client.get(f"/api/search?query=%23{named.id}&filter=open").json()["items"]
        nothing = client.get("/api/search?query=%2399999&filter=open").json()["items"]

    assert [item["id"] for item in found] == [named.id, mentions.id]
    assert nothing == []


def test_a_bare_number_stays_a_text_search():
    """Invoice and order numbers are text: "1649" alone does not jump to an id."""
    named = _entry("Hecke schneiden")
    invoice = _entry(f"Rechnung {named.id}")

    with _client() as client:
        found = client.get(f"/api/search?query={named.id}").json()["items"]

    assert [item["id"] for item in found] == [invoice.id]
