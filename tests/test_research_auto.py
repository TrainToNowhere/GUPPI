"""The research that happens on its own.

A capture that asks for facts the organizer cannot know — a price, a version,
a comparison — is answered from the web, the answer is written into the notes
of the entry the capture produced, and the chat says so.

The rules the tests below pin down:

* nothing happens without a reason: a task, an appointment or a note about
  what the user just said costs no call;
* a capture is never lost because the web was not reachable;
* the result belongs to the entry, not to a second entry of its own.
"""

from __future__ import annotations

from conftest import FakeLlmClient

from guppi.llm.schemas import ParsedItem, ParsedItems, ResearchNeed, RouterResult
from guppi.pipeline import Pipeline
from guppi.services import items as items_service
from guppi.services import research, settings


def _route():
    return RouterResult(new_items=True, commands=False, question=False)


def _parsed(title="Preise vergleichen"):
    return ParsedItems(items=[ParsedItem(type="TASK", title=title)])


# --- the cheap check -------------------------------------------------------

def test_a_plain_task_needs_no_research():
    assert research.may_need_research("Wohnung putzen") is False
    assert research.may_need_research("Morgen 14:00 Meeting mit Weber") is False


def test_a_question_or_a_fact_word_may_need_research():
    assert research.may_need_research("Was ist der aktuelle Preis?") is True
    assert research.may_need_research("aktuelle Version von Python") is True
    assert research.may_need_research("Vergleich der besten Notiz-Apps") is True


def test_an_empty_message_needs_no_research():
    assert research.may_need_research("") is False
    assert research.may_need_research("   ") is False


# --- the research on its own -----------------------------------------------

def test_a_capture_that_needs_facts_gets_the_answer_in_its_notes(monkeypatch):
    hits = [
        research.SearchResult("Preisliste", "https://example.org/preise", "Aktuelle Preise."),
    ]
    searched: dict = {}

    def fake_search(query, max_results=6):
        searched["q"] = query
        return hits

    monkeypatch.setattr(research, "search", fake_search)
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed()],
            "research_need": [ResearchNeed(needed=True, query="aktuelle Preise")],
            "research": ["Der aktuelle Preis liegt bei 10 Euro."],
        }
    )

    summary = Pipeline(client).process("Was kostet der Drucker aktuell?")

    # The search ran with the query the model chose.
    assert searched["q"] == "aktuelle Preise"
    # The entry the capture produced carries the answer.
    created = summary["created"][0]
    item = items_service.get(created["id"])
    assert "Der aktuelle Preis liegt bei 10 Euro." in item.notes
    assert "https://example.org/preise" in item.notes
    # The chat is told about it.
    assert summary["research"]["item_id"] == created["id"]
    assert summary["research"]["sources"] == [
        {"title": "Preisliste", "url": "https://example.org/preise"}
    ]


def test_a_capture_without_facts_is_left_alone():
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed("Wohnung putzen")],
        }
    )

    summary = Pipeline(client).process("Wohnung putzen")

    assert "research" not in summary
    assert not any(feature == "research_need" for feature, _ in client.calls)


def test_the_model_may_say_no_even_when_the_wording_asks():
    """The wording is only a hint — the model has the last word."""
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed()],
            "research_need": [ResearchNeed(needed=False, query="")],
        }
    )

    summary = Pipeline(client).process("Wie funktioniert der Vergleich?")

    assert "research" not in summary
    assert items_service.get(summary["created"][0]["id"]).notes in (None, "")


def test_the_switch_turns_the_research_off():
    settings.set("auto_research", "0")
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed()],
        }
    )

    summary = Pipeline(client).process("Was kostet der Drucker aktuell?")

    assert "research" not in summary
    assert not any(feature == "research_need" for feature, _ in client.calls)


def test_a_broken_web_does_not_lose_the_capture(monkeypatch):
    def broken(query, max_results=6):
        raise research.ResearchUnavailable("no ddgs")

    monkeypatch.setattr(research, "search", broken)
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed()],
            "research_need": [ResearchNeed(needed=True, query="preise")],
        }
    )

    summary = Pipeline(client).process("Was kostet der Drucker aktuell?")

    # The entry is there — that is what matters.
    assert summary["created"]
    assert items_service.get(summary["created"][0]["id"]) is not None
    assert "research" not in summary


def test_the_note_is_written_into_the_entry_and_not_into_a_second_one(monkeypatch):
    hits = [research.SearchResult("Preisliste", "https://example.org/preise", "Preise.")]
    monkeypatch.setattr(research, "search", lambda query, max_results=6: hits)
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed()],
            "research_need": [ResearchNeed(needed=True, query="preise")],
            "research": ["10 Euro."],
        }
    )

    summary = Pipeline(client).process("Was kostet der Drucker aktuell?")

    assert len(summary["created"]) == 1
    assert len(items_service.list_active()) == 1


def test_the_research_note_carries_a_heading_and_the_sources():
    hits = [research.SearchResult("Preisliste", "https://example.org/preise", "Preise.")]
    note = research.as_note("10 Euro.", hits)

    assert note.startswith(research.NOTE_HEADING)
    assert "10 Euro." in note
    assert "https://example.org/preise" in note


# --- the user is told ------------------------------------------------------

def test_the_app_finds_the_newest_research():
    """The app says the research is done — from another page, too."""
    from guppi.db.engine import session
    from guppi.db.models import ChatMessage

    with session() as s:
        s.add(ChatMessage(capture_id=None, summary_json={"research": {"item_id": 7, "title": "Drucker"}}))
        s.flush()

    found = research.latest_summary()

    assert found["title"] == "Drucker"
    assert found["item_id"] == 7


def test_without_a_research_there_is_nothing_to_say():
    assert research.latest_summary() is None


def test_the_runtime_pushes_a_notice_for_a_research():
    """The notice is what tells the user that the app went to the web."""
    import asyncio

    from guppi.db.engine import session
    from guppi.db.models import ChatMessage
    from guppi.web.runtime import Runtime

    with session() as s:
        s.add(ChatMessage(capture_id=None, summary_json={"research": {"item_id": 7, "title": "Drucker"}}))
        s.flush()

    runtime = Runtime(FakeLlmClient({}))
    asyncio.run(runtime._announce_research())

    messages = [event["message"] for event in runtime.events.events]
    assert any("Drucker" in message for message in messages)

    # It is said once, not with every capture.
    asyncio.run(runtime._announce_research())
    assert len([event for event in runtime.events.events if "Drucker" in event["message"]]) == 1


def test_the_raw_sentence_is_never_sent_as_the_query(monkeypatch):
    """A privacy review (2026-11-23): without a query from the model, the
    dictated sentence itself went to the web search. A dictation is private;
    no query, no search."""
    calls: list = []
    monkeypatch.setattr(research, "search", lambda query, max_results=6: calls.append(query) or [])
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_parsed()],
            "research_need": [ResearchNeed(needed=True, query="")],
        }
    )

    summary = Pipeline(client).process("Was kostet der Drucker für Frau Berger aktuell?")

    assert calls == []
    assert summary["created"]
