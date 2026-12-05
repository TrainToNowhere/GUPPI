"""services/cues.py: reminders that wait for a cue, not for a time.

"Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen." A memory reminds you
when the person turns up, not at 9:00. The cue is kept as a visible tag
("wenn-kaya") on the entry; a later sentence or today's appointment that names
the cue brings the entry back.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from conftest import FakeLlmClient

from guppi.db.models import ItemType
from guppi.llm.schemas import ParsedItem, ParsedItems, RouterResult
from guppi.pipeline import Pipeline
from guppi.services import cues
from guppi.services import items as items_service


@pytest.mark.parametrize(
    ("text", "tokens"),
    [
        ("Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen", ["kaya"]),
        ("wenn ich das nächste Mal im Baumarkt bin, Dübel mitnehmen", ["baumarkt"]),
        ("Sobald ich mit Frau Berger spreche: Termin für die Steuer ausmachen", ["berger"]),
        ("Wenn ich Oma besuche, die Fotos mitbringen", ["oma"]),
        # Lot's own first reminder (E46): work on a thing is a cue as well.
        ("Wenn ich parse_items.txt anfasse, den Korpus laufen lassen", ["parse_items", "txt"]),
        ("Wenn ich das nächste Mal an der Steuer arbeite, Belege scannen", ["steuer"]),
        ("Sobald ich die Präsentation öffne, Folie 3 kürzen", ["präsentation"]),
        ("Wenn ich den Vertrag bearbeite, Kündigungsfrist prüfen", ["vertrag"]),
        ("Wenn ich zu Hause bin, das Paket öffnen", ["hause"]),
    ],
)
def test_a_cue_sentence_names_its_cue(text, tokens):
    assert cues.parse_cue(text) == tokens


@pytest.mark.parametrize(
    "text",
    [
        "Morgen Kaya anrufen", "Wenn es regnet, Schirm mitnehmen", "Kickoff am Donnerstag um 15 Uhr", "",
        "Wenn ich Zeit habe, aufräumen",
        # A state of mine is no cue anything could name later (E46).
        "Wenn ich fertig bin, die Mail schreiben", "Wenn ich zurück bin, den Bericht lesen",
        "Wenn ich wieder fit bin, laufen gehen",
    ],
)
def test_anything_else_has_no_cue(text):
    assert cues.parse_cue(text) == []


def _capture(text: str, *items: ParsedItem, now: datetime | None = None):
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=False, question=False)],
            "parse_items": [ParsedItems(items=list(items))],
        }
    )
    return Pipeline(client).process(text, now=now)


def test_the_cue_becomes_a_visible_tag_on_the_entry():
    _capture("Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen",
             ParsedItem(type="TASK", title="Nach dem Schlüssel fragen", tags=["schlüssel"]))

    task = items_service.list_active(ItemType.TASK)[0]
    assert "wenn-kaya" in task.tags and "schlüssel" in task.tags


def test_a_later_sentence_that_names_the_cue_brings_the_entry_back():
    _capture("Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen",
             ParsedItem(type="TASK", title="Nach dem Schlüssel fragen"))

    summary = _capture("Morgen 10 Uhr Meeting mit Herrn Kaya",
                       ParsedItem(type="APPOINTMENT", title="Meeting mit Herrn Kaya", due_date="2026-11-24",
                                  due_time="10:00"), now=datetime(2026, 11, 23, 9, 0))

    assert [cue["title"] for cue in summary["cues"]] == ["Nach dem Schlüssel fragen"]
    assert summary["cues"][0]["cue"] == "kaya"


def test_the_cue_sentence_does_not_trigger_itself_and_done_cues_are_quiet():
    first = _capture("Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen",
                     ParsedItem(type="TASK", title="Nach dem Schlüssel fragen"))
    assert first.get("cues", []) == []

    items_service.set_done(items_service.list_active(ItemType.TASK)[0].id, True)
    later = _capture("Kaya hat angerufen", ParsedItem(type="NOTE", title="Kaya hat angerufen"))

    assert later.get("cues", []) == []


def test_a_word_inside_another_word_is_no_cue():
    _capture("Wenn ich Oma besuche, die Fotos mitbringen", ParsedItem(type="TASK", title="Fotos mitbringen"))

    summary = _capture("Tomaten kaufen", ParsedItem(type="SHOPPING_ITEM", title="Tomaten"))

    assert summary.get("cues", []) == []


def test_todays_appointment_with_the_cue_surfaces_on_the_overview():
    _capture("Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen",
             ParsedItem(type="TASK", title="Nach dem Schlüssel fragen"))
    today = datetime.now().replace(hour=23, minute=0, second=0, microsecond=0)
    items_service.create(ItemType.APPOINTMENT, "Jour fixe mit Kaya", due_at=today)
    items_service.create(ItemType.APPOINTMENT, "Kaya nächste Woche", due_at=today + timedelta(days=7))

    hits = cues.due_today()

    assert [(hit["title"], hit["appointment"]) for hit in hits] == [("Nach dem Schlüssel fragen", "Jour fixe mit Kaya")]


def test_the_reminder_is_titled_with_what_to_do():
    """Live with qwen3.5:4b: "Wenn ich Herrn Kaya sehe, nach dem Beamer fragen"
    became "Herrn Kaya nachfragen" — the reminder came back without the beamer.
    The sentence names the action after its condition; that is the title."""
    _capture("Wenn ich Herrn Kaya sehe, nach dem Beamer fragen",
             ParsedItem(type="TASK", title="Herrn Kaya nachfragen", notes="Nach dem Beamer"))

    task = items_service.list_active(ItemType.TASK)[0]
    assert task.title == "Nach dem Beamer fragen"


def test_a_long_action_keeps_the_models_title():
    _capture("Wenn ich Oma besuche, die alten Fotos aus dem Keller und die Briefe von Opa und das Rezeptbuch mitbringen",
             ParsedItem(type="TASK", title="Sachen für Oma mitbringen"))

    assert items_service.list_active(ItemType.TASK)[0].title == "Sachen für Oma mitbringen"


# --- asked from outside the chat (MCP, E46) --------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from guppi.web.app import create_app  # noqa: E402


def test_the_api_says_what_waits_for_a_text():
    """Lot works on files, not in the chat: before touching parse_items.txt it
    asks what waits for that — the reminder must answer there too."""
    waiting = items_service.create(ItemType.TASK, "Korpus laufen lassen", tags=["wenn-parse_items-txt"])
    items_service.create(ItemType.TASK, "Nach dem Beamer fragen", tags=["wenn-kaya"])

    body = TestClient(create_app()).get("/api/cues", params={"text": "ändere guppi/prompts/parse_items.txt"}).json()

    assert body["cues"] == [{"id": waiting.id, "title": "Korpus laufen lassen", "cue": "parse_items txt"}]


def test_without_a_text_the_api_lists_every_open_cue():
    items_service.create(ItemType.TASK, "Nach dem Beamer fragen", tags=["wenn-kaya"])
    done = items_service.create(ItemType.TASK, "Alt", tags=["wenn-oma"])
    items_service.set_done(done.id, True)

    body = TestClient(create_app()).get("/api/cues").json()

    assert [cue["title"] for cue in body["cues"]] == ["Nach dem Beamer fragen"]

