"""Entries dragged into the chat input travel with the message as context.

The message stores id, type and title of each (a badge still names an entry
deleted since); the pipeline reads the entries as they are now. A command is
applied to an attached entry instead of being searched for by its words, a
question is answered with the attached entries in a section of their own, and
a research request takes them as its background.
"""

from __future__ import annotations

from conftest import FakeLlmClient
from fastapi.testclient import TestClient
import pytest

from guppi import worker
from guppi.db.models import CaptureMode, ItemType
from guppi.llm.schemas import (
    AskQuery,
    ParsedCommand,
    ParsedCommands,
    ResearchQuery,
    RouterResult,
    Selection,
)
from guppi.pipeline import Pipeline
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import ollama_check, research, voice
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        ollama_check, "check", lambda url, models: ollama_check.OllamaStatus(reachable=True)
    )
    monkeypatch.setattr(ollama_check, "list_models", lambda *a, **k: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


# --- the API -------------------------------------------------------------


def test_a_message_keeps_its_attached_entries(client):
    task = items_service.create(type=ItemType.TASK, title="Angebot schreiben")

    response = client.post("/api/chat", json={"text": "bis Freitag", "mode": "CAPTURE", "context": [task.id]})

    assert response.status_code == 200
    assert response.json()["capture"]["context"] == [
        {"id": task.id, "type": "TASK", "title": "Angebot schreiben", "gone": False}
    ]


def test_a_deleted_entry_keeps_its_badge_marked_as_gone():
    task = items_service.create(type=ItemType.TASK, title="Angebot schreiben")
    capture = capture_service.enqueue(
        "erledigt", context_items=capture_service.context_snapshot([task.id], CaptureMode.CAPTURE)
    )
    items_service.archive(task.id)

    from guppi.web import serializers

    assert serializers.capture(capture_service.get(capture.id))["context"] == [
        {"id": task.id, "type": "TASK", "title": "Angebot schreiben", "gone": True}
    ]


@pytest.mark.parametrize("mode", ["REVIEW", "MEETING"])
def test_review_and_meeting_take_no_attachment(client, mode):
    task = items_service.create(type=ItemType.TASK, title="Angebot")

    response = client.post("/api/chat", json={"text": "x", "mode": mode, "context": [task.id]})

    assert response.status_code == 422


def test_at_most_five_entries_are_attached(client):
    ids = [items_service.create(type=ItemType.NOTE, title=f"Notiz {n}").id for n in range(6)]

    response = client.post("/api/chat", json={"text": "x", "mode": "ASK", "context": ids})

    assert response.status_code == 422


def test_an_unknown_entry_is_refused(client):
    response = client.post("/api/chat", json={"text": "x", "mode": "ASK", "context": [4711]})

    assert response.status_code == 422


def test_the_same_entry_twice_is_attached_once():
    task = items_service.create(type=ItemType.TASK, title="Angebot")

    snapshot = capture_service.context_snapshot([task.id, task.id], CaptureMode.ASK)

    assert [entry["id"] for entry in snapshot] == [task.id]


# --- capture: commands ---------------------------------------------------


def _command(action="COMPLETE", terms=("irgendwas",)):
    return ParsedCommand(action=action, search_terms=list(terms), reason="Erledigt.")


def test_a_command_applies_to_the_one_attached_entry_whatever_its_words():
    attached = items_service.create(type=ItemType.TASK, title="Angebot schreiben")
    namesake = items_service.create(type=ItemType.TASK, title="irgendwas anderes")
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=False, commands=True, question=False)],
            "parse_commands": [ParsedCommands(commands=[_command()])],
        }
    )

    summary = Pipeline(client).process("ist erledigt", context=[attached])

    assert [entry["item_id"] for entry in summary["applied"]] == [attached.id]
    assert items_service.get(attached.id).done is True
    assert items_service.get(namesake.id).done is False
    router_message = next(user for feature, user in client.calls if feature == "router")
    assert "Attached entries" in router_message and "Angebot schreiben" in router_message


def test_among_several_attached_entries_the_model_picks():
    first = items_service.create(type=ItemType.TASK, title="Angebot schreiben")
    second = items_service.create(type=ItemType.TASK, title="Rechnung prüfen")
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=False, commands=True, question=False)],
            "parse_commands": [ParsedCommands(commands=[_command(terms=["Rechnung"])])],
            "select_target": [Selection(selected_id=second.id)],
        }
    )

    Pipeline(client).process("die Rechnung ist erledigt", context=[first, second])

    assert items_service.get(second.id).done is True
    assert items_service.get(first.id).done is False
    selection = next(user for feature, user in client.calls if feature == "select_target")
    assert f"id={first.id}" in selection and f"id={second.id}" in selection


# --- ask -----------------------------------------------------------------


def test_a_question_is_answered_with_the_attached_entries_in_their_own_section():
    attached = items_service.create(
        type=ItemType.NOTE, title="Projekt Nordlicht", notes="Budget 40.000 €"
    )
    client = FakeLlmClient(
        {
            "ask_query": [AskQuery(keywords=["Nordlicht"])],
            "ask_answer": ["Das Budget liegt bei 40.000 €."],
        }
    )

    Pipeline(client).process_ask("wie hoch ist das budget?", context=[attached])

    answer_message = next(user for feature, user in client.calls if feature == "ask_answer")
    attached_part, data_part = answer_message.split("Data:", 1)
    assert "Attached entries" in attached_part and "Budget 40.000 €" in attached_part
    assert "Projekt Nordlicht" not in data_part  # not repeated in the found data


# --- research ------------------------------------------------------------


def test_research_takes_the_attached_entries_as_background(monkeypatch):
    attached = items_service.create(type=ItemType.IDEA, title="Solaranlage aufs Dach")
    monkeypatch.setattr(
        research, "search",
        lambda query, max_results=6: [research.SearchResult("Solar", "https://example.com", "Text")],
    )
    client = FakeLlmClient(
        {
            "research_query": [ResearchQuery(query="solaranlage förderung")],
            "research": ["Es gibt Förderung [1]."],
        }
    )

    Pipeline(client).process_research("gibt es dafür förderung?", context=[attached])

    for feature in ("research_query", "research"):
        message = next(user for name, user in client.calls if name == feature)
        assert "Solaranlage aufs Dach" in message, feature


# --- the worker ----------------------------------------------------------


def test_the_worker_hands_the_live_entries_to_the_pipeline():
    """The worker reads the entries as they are now — and skips the generic
    "what is open" lookup, because the message is about the attachment."""
    attached = items_service.create(type=ItemType.TASK, title="Angebot schreiben")
    capture_service.enqueue(
        "welche aufgaben sind offen",
        CaptureMode.ASK,
        context_items=capture_service.context_snapshot([attached.id], CaptureMode.ASK),
    )
    client = FakeLlmClient(
        {"ask_query": [AskQuery()], "ask_answer": ["Offen ist: Angebot schreiben."]}
    )

    assert worker.process_one(client) is True

    answer_message = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Attached entries" in answer_message and "Angebot schreiben" in answer_message
