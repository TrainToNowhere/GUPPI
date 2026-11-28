"""services/focus.py: "what am I busy with?" answered from the tags, no model."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from conftest import FakeLlmClient

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import CaptureMode, Item, ItemType
from guppi.i18n import set_language
from guppi.services import capture as capture_service
from guppi.services import focus
from guppi.services import items as items_service

NOW = datetime(2026, 11, 23, 12, 0)


@pytest.fixture(autouse=True)
def german():
    set_language("de")
    yield
    set_language("de")


def entry(title: str, tags: list[str], days_ago: int = 0) -> Item:
    item = items_service.create(ItemType.TASK, title, tags=tags)
    stamp = NOW - timedelta(days=days_ago)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return item


@pytest.mark.parametrize(
    "text",
    [
        "Woran arbeite ich gerade?",
        "woran arbeite ich",
        "Was beschäftigt mich gerade?",
        "Womit beschäftige ich mich im Moment?",
        "Welche Themen habe ich gerade?",
        "Was sind meine Themen?",
        "Zeig mir meine Themen",
        "What am I working on?",
        "What's on my mind?",
        "What are my topics?",
    ],
)
def test_a_question_about_the_focus_is_recognized(text: str):
    assert focus.is_request(text)


@pytest.mark.parametrize(
    "text",
    [
        "Notiz: woran arbeite ich nächste Woche, mit Lisa klären",
        "Themen für das Meeting sammeln",
        "Aufgabe: Themen für den Blog überlegen",
        "Welche Termine habe ich morgen?",
        "offene Aufgaben",
        "",
        # Review 2026-11-23: a dictation that only *opens* with the question
        # must be captured, not answered — its other sentences are entries.
        "Woran arbeite ich gerade? Ich muss noch die Rechnung an Müller bezahlen und den Zahnarzt anrufen.",
        "Was beschäftigt mich gerade, das Angebot für die Stadtwerke muss bis Freitag raus und dann noch "
        "die Folien für den Kickoff vorbereiten und die Teilnehmerliste prüfen",
    ],
)
def test_anything_else_stays_what_it_is(text: str):
    assert not focus.is_request(text)


def test_the_answer_names_the_busiest_topics_first():
    for n in range(3):
        entry(f"a{n}", ["stadtwerke", "angebot"], n + 1)
    entry("b", ["umzug"], 2)

    answer = focus.summary(NOW)["answer"]

    assert answer.index("stadtwerke") < answer.index("umzug")
    assert "angebot" in answer


def test_the_answer_mentions_dormant_topics():
    entry("a", ["kunde"], 1)
    entry("alt", ["website"], 40)

    answer = focus.summary(NOW)["answer"]

    assert "website" in answer
    assert "40" in answer


def test_an_empty_database_gets_an_honest_answer():
    answer = focus.summary(NOW)["answer"]

    assert answer == focus.t("focus.none")


def test_only_the_last_two_weeks_count_as_now():
    entry("alt", ["steuer"], 20)
    entry("neu", ["garten"], 3)

    answer = focus.summary(NOW)["answer"]
    busy = answer.split("\n\n")[1]

    assert "garten" in busy
    assert "steuer" not in busy


def test_the_summary_creates_and_changes_nothing():
    entry("a", ["kunde"], 1)

    summary = focus.summary(NOW)

    assert summary["created"] == [] and summary["applied"] == []


def test_the_worker_answers_without_a_model():
    items_service.create(ItemType.TASK, "a", tags=["kunde"])
    capture_service.enqueue("Woran arbeite ich gerade?", CaptureMode.ASK)
    client = FakeLlmClient({})

    assert worker.process_one(client) is True

    assert client.calls == []
    summary = capture_service.history()[-1][1].summary_json
    assert "kunde" in summary["answer"]


def test_the_api_hands_out_the_same_answer():
    items_service.create(ItemType.TASK, "a", tags=["kunde"])
    from fastapi.testclient import TestClient

    from guppi.web.app import create_app

    body = TestClient(create_app()).get("/api/focus").json()

    assert "kunde" in body["answer"]
