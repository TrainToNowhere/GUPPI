"""Ask finds by words and meaning when the vector index is ready (journal E133)."""

from __future__ import annotations

from datetime import datetime

import pytest
from conftest import FakeLlmClient
from fake_embedder import FakeEmbedder

from guppi.db.models import ItemType
from guppi.llm.schemas import AskQuery
from guppi.pipeline import Pipeline
from guppi.services import embeddings, items as items_service, vector_index

NOW = datetime(2026, 12, 1, 9, 0)
LONG = ("Einleitung " * 300) + "\n\n# Budget\n\nDas Budget beträgt 48000 Euro für das Projekt Zugspitze.\n\n" + ("Nachwort " * 300)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    vector_index.forget()
    fake = FakeEmbedder()
    monkeypatch.setattr(embeddings, "get", lambda: fake)
    yield fake
    vector_index.forget()


def _data(question: str, query: AskQuery) -> str:
    client = FakeLlmClient({"ask_query": [query], "ask_answer": ["Antwort"]})
    Pipeline(client).process_ask(question, NOW)
    return next(user for feature, user in client.calls if feature == "ask_answer").split("Data:\n", 1)[1]


def test_a_content_question_finds_by_meaning_and_shows_the_passage(engine):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    items_service.create(type=ItemType.NOTE, title="Kuchen", notes="Zimt")
    vector_index.refresh(embedder=engine)
    # colibri's keywords miss the note entirely; words and meaning of the question itself find it.
    data = _data("Wie hoch ist das Budget für die Zugspitze?", AskQuery(keywords=["Finanzen"]))
    assert "Projektwiki" in data and "48000 Euro" in data


def test_a_period_question_keeps_the_old_way(engine):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    vector_index.refresh(embedder=engine)
    data = _data("Was habe ich heute erfasst?",
                 AskQuery(keywords=[], about="created", period_start="2026-12-01", period_end="2026-12-01"))
    assert "48000" not in data  # no hybrid passage: a period question keeps the start-of-note excerpt


def test_without_a_ready_index_ask_works_as_before(engine):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    data = _data("Wie hoch ist das Budget für die Zugspitze?", AskQuery(keywords=["Zugspitze"]))
    assert "Projektwiki" in data  # found by the keyword path (E122 excerpt)


# --- a period only where the question names one (E134) ----------------------

from guppi.ask import _asks_about_time  # noqa: E402


@pytest.mark.parametrize("question", [
    "Was habe ich letzte Woche erfasst?", "Was war vorige Woche?", "Was habe ich im Oktober notiert?",
    "Was steht am Freitag an?", "Was habe ich seit Montag erledigt?", "Was kam diesen Monat dazu?",
    "Was habe ich dieses Jahr gemacht?", "Was habe ich vorgestern notiert?", "Was war in den letzten drei Tagen?",
    "Was steht nächsten Monat an?", "Was ist im letzten Quartal passiert?",
])
def test_these_questions_name_a_period(question):
    assert _asks_about_time(question)


@pytest.mark.parametrize("question", [
    "Wie hoch ist das Budget für die Zugspitze?", "Wo ist der Ersatzschlüssel?", "Was weiß ich über Kaya?",
])
def test_these_questions_name_no_period(question):
    assert not _asks_about_time(question)


def test_a_period_the_model_read_into_a_subject_question_is_dropped(engine):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    vector_index.refresh(embedder=engine)
    data = _data("Wie hoch ist das Budget für die Zugspitze?",
                 AskQuery(keywords=["Budget"], period_start="2026-11-01", period_end="2026-11-30"))
    assert "48000 Euro" in data  # hybrid with its passage, not a November window


def test_a_period_question_with_a_subject_gets_the_hybrid_hits_too(engine):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    vector_index.refresh(embedder=engine)
    data = _data("Was stand letzte Woche zum Budget der Zugspitze?",
                 AskQuery(keywords=["Budget"], period_start="2025-01-01", period_end="2025-01-07"))
    assert "48000 Euro" in data  # not in the window, but found by words and meaning


# --- a whole chunk per note where the list is ranked (E155) ------------------

def _ranked_flags(monkeypatch, question: str, query: AskQuery) -> list[bool]:
    from guppi.services import agenda

    seen = []
    real = agenda.format_items

    def spy(*args, **kwargs):
        seen.append(kwargs.get("ranked", False))
        return real(*args, **kwargs)

    monkeypatch.setattr(agenda, "format_items", spy)
    _data(question, query)
    return seen


def test_a_subject_question_ranked_by_the_hybrid_search_gives_whole_chunks(engine, monkeypatch):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    vector_index.refresh(embedder=engine)
    assert _ranked_flags(monkeypatch, "Wie hoch ist das Budget für die Zugspitze?", AskQuery(keywords=["Budget"])) == [True]


def test_without_the_hybrid_ranking_each_note_keeps_the_short_share(engine, monkeypatch):
    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes=LONG)
    assert _ranked_flags(monkeypatch, "Wie hoch ist das Budget für die Zugspitze?", AskQuery(keywords=["Zugspitze"])) == [False]


# --- the chat shows only the close hits; the model still reads all (E165) ------------------------------------

def test_the_chat_shows_the_close_hits_and_the_model_reads_all(engine, monkeypatch):
    from guppi.services import retrieval

    best = items_service.create(type=ItemType.NOTE, title="Reiseantrag", notes="Im Portal stellen")
    stranger = items_service.create(type=ItemType.NOTE, title="Kuchen", notes="Zimt")
    monkeypatch.setattr(vector_index, "ready", lambda: True)
    monkeypatch.setattr(retrieval, "search", lambda text: [retrieval.Hit(best.id, None, close=True),
                                                           retrieval.Hit(stranger.id, None, close=False)])
    shown: list[dict] = []
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Reiseantrag"])], "ask_answer": ["Antwort"]})
    Pipeline(client, on_found=shown.append).process_ask("Wie stelle ich einen Reiseantrag?", NOW)

    assert [entry["id"] for entry in shown[0]["entries"]] == [best.id]
    assert shown[0]["total"] == 2 and shown[0]["best"] is True
    data = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Kuchen" in data


def test_after_a_ranked_search_the_keyword_request_adds_no_entries(engine, monkeypatch):
    # E165: on 64 questions the request's extra entries never held the target the search missed — but 20–30 strangers.
    from guppi.services import retrieval

    best = items_service.create(type=ItemType.NOTE, title="Harmonische Farbpaletten", notes="Farbkreis")
    items_service.create(type=ItemType.NOTE, title="Wandfarbe Flur", notes="Farbe kaufen")
    monkeypatch.setattr(vector_index, "ready", lambda: True)
    monkeypatch.setattr(retrieval, "search", lambda text: [retrieval.Hit(best.id, None)])

    data = _data("Wie wähle ich eine harmonische Farbpalette aus?", AskQuery(keywords=["Farbe"]))

    assert "Harmonische Farbpaletten" in data and "Wandfarbe" not in data


def test_after_a_ranked_search_the_request_names_no_count_of_entries_it_did_not_add(engine, monkeypatch):
    from guppi.services import retrieval

    best = items_service.create(type=ItemType.NOTE, title="Harmonische Farbpaletten", notes="Farbkreis")
    items_service.create(type=ItemType.NOTE, title="Wandfarbe Flur", notes="Farbe kaufen")
    monkeypatch.setattr(vector_index, "ready", lambda: True)
    monkeypatch.setattr(retrieval, "search", lambda text: [retrieval.Hit(best.id, None)])
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Farbe"])], "ask_answer": ["Antwort"]})

    summary = Pipeline(client).process_ask("Wie wähle ich eine harmonische Farbpalette aus?", NOW)

    assert summary["query"] and "query_count" not in summary


def test_without_numpy_a_question_takes_the_keyword_path(monkeypatch):
    """#1634 follow-up: the phone app has no numpy — importing the index must not cost the answer."""
    import sys

    items_service.create(type=ItemType.NOTE, title="Projektwiki", notes="Das Budget beträgt 48000 Euro.")
    import guppi.services

    for name in ('retrieval', 'vector_index'):
        # `from guppi.services import x` now raises ImportError, as on a machine without numpy
        monkeypatch.setitem(sys.modules, f"guppi.services.{name}", None)
        monkeypatch.delattr(guppi.services, name, raising=False)

    data = _data("Wie hoch ist das Budget?", AskQuery(keywords=["Budget"]))

    assert "Projektwiki" in data
