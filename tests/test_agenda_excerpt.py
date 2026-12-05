"""The answer model sees the passage the search found, not only the note's start (journal E122)."""

from __future__ import annotations

from types import SimpleNamespace

from guppi.db.models import ItemType
from guppi.services import agenda


def _note(notes: str, title: str = "Wiki") -> SimpleNamespace:
    return SimpleNamespace(
        id=1, type=ItemType.NOTE, title=title, notes=notes, due_at=None, category=None, tags=[], priority=None,
        done=False, created_at=None, external_source=None,
    )


LONG = ("Einleitung " * 300) + "Das Budget beträgt 48000 Euro für das Projekt Zugspitze. " + ("Nachwort " * 300)


def test_without_keywords_the_start_is_shown():
    block = agenda.format_items([_note(LONG)], include_notes=True)
    assert "Einleitung" in block and "48000" not in block


def test_a_keyword_in_the_tail_brings_its_passage():
    block = agenda.format_items([_note(LONG)], include_notes=True, keywords=["Zugspitze"])
    assert "48000 Euro" in block and "Zugspitze" in block
    notes_line = block.split("notes: ", 1)[1]
    assert notes_line.startswith("…")  # the cut at the front is marked
    assert len(notes_line) <= agenda.NOTES_FEW


def test_the_match_is_case_insensitive():
    block = agenda.format_items([_note(LONG)], include_notes=True, keywords=["zugspitze"])
    assert "48000 Euro" in block


def test_a_tag_keyword_is_a_tag_not_a_word_in_the_text():
    # The search matches "#zugspitze" against tags only (agenda.search); the text keeps its start.
    block = agenda.format_items([_note(LONG)], include_notes=True, keywords=["#zugspitze"])
    assert block.split("notes: ", 1)[1].startswith("Einleitung")


def test_a_short_word_is_matched_as_a_whole_word_like_the_search():
    text = "Das Wiki liegt im Intranet. " + ("Füllwort " * 300) + "Die KI-Strategie kostet 7000 Euro. " + ("Ende " * 50)
    block = agenda.format_items([_note(text)], include_notes=True, keywords=["KI"])
    assert "7000 Euro" in block


def test_a_letter_that_grows_in_lower_case_does_not_shift_the_window():
    text = ("İ" * 2500) + " Das Budget beträgt 48000 Euro für das Projekt Zugspitze. " + ("Nachwort " * 300)
    block = agenda.format_items([_note(text)], include_notes=True, keywords=["Zugspitze"])
    assert "Zugspitze" in block and "48000 Euro" in block


def test_a_keyword_within_the_start_keeps_the_start():
    text = "Zugspitze am Anfang. " + ("Füllwort " * 400)
    block = agenda.format_items([_note(text)], include_notes=True, keywords=["Zugspitze"])
    assert block.split("notes: ", 1)[1].startswith("Zugspitze am Anfang")


def test_many_entries_use_the_short_window_around_the_match():
    notes = [_note(LONG, title=f"Wiki {n}") for n in range(5)]
    block = agenda.format_items(notes, include_notes=True, keywords=["Zugspitze"])
    lines = [line for line in block.split("\n") if line.strip().startswith("notes:")]
    assert len(lines) == 5
    assert all("Zugspitze" in line for line in lines)
    assert all(len(line.strip()) <= len("notes: ") + agenda.NOTES_EACH for line in lines)


def test_a_keyword_only_in_the_title_keeps_the_start():
    block = agenda.format_items([_note(LONG, title="Bergtour")], include_notes=True, keywords=["Bergtour"])
    assert block.split("notes: ", 1)[1].startswith("Einleitung")


def test_an_empty_keyword_does_not_shift_the_match():
    block = agenda.format_items([_note(LONG)], include_notes=True, keywords=["", "#", "Zugspitze"])
    assert "48000 Euro" in block


def test_ask_hands_the_found_passage_to_the_answer_model():
    from datetime import datetime

    from conftest import FakeLlmClient
    from guppi.llm.schemas import AskQuery
    from guppi.pipeline import Pipeline
    from guppi.services import items as items_service

    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Zugspitze"])], "ask_answer": ["Antwort"]})
    Pipeline(client).process_ask("Wie hoch ist das Budget für die Zugspitze?", datetime(2026, 12, 1, 9, 0))
    message = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "48000 Euro" in message


def test_a_found_passage_travels_whole_among_many_entries():
    # E141/E146/E151/E155: a whole chunk per note gave more right answers than 400 characters, 13:2
    # discordant over four samples; 44 % of the passages the index finds were longer than 400.
    from guppi.services import chunking

    passage = "Kopf\n" + ("Absatz über das Projekt Zugspitze mit vielen Einzelheiten. " * 18)[: chunking.CHUNK - 10]
    items = [SimpleNamespace(**{**vars(_note(LONG)), "id": number}) for number in range(1, 6)]
    block = agenda.format_items(items, include_notes=True, passages={1: passage}, ranked=True)
    first = block.split("notes: ", 1)[1].split("\n", 1)[0]
    assert len(first) > 1000 and not first.endswith("…")


def test_a_list_in_date_order_keeps_the_gist_of_each():
    # Not ranked: the asked-about note may come late, so every note keeps its share (ask_excerpt.py, E155).
    items = [SimpleNamespace(**{**vars(_note("w" * 1000)), "id": number}) for number in range(1, 11)]
    block = agenda.format_items(items, include_notes=True)
    assert block.count("notes: ") == 10
