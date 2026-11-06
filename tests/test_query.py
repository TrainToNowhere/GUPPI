"""The backend request behind a question.

A question about the entries ("erstelle aus allen offenen Aufgaben zu
MindUnloadDesktop einen Prompt") used to be answered from a period and a few
keywords. The request the app actually ran was invisible — and it did not
exist: the answer came from the model's summary of the data block.

These tests pin down the request language (parse, run, build) and the example
from the requirement: the question has to end in a request that runs and
returns the entries it names.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from mindunload.db.models import ItemType
from mindunload.services import items as items_service
from mindunload.services import query as entry_query


# --- the language ----------------------------------------------------------

def test_a_request_is_read_back():
    parsed = entry_query.parse("where title contains MindUnloadDesktop and type = NOTE")

    assert [(c.field, c.op, c.value) for c in parsed.conditions] == [
        ("title", "contains", "MindUnloadDesktop"),
        ("type", "=", "NOTE"),
    ]


def test_the_request_reads_quoted_texts():
    parsed = entry_query.parse('where title contains "Mind Unload" and status = open')

    assert parsed.conditions[0].value == "Mind Unload"
    assert parsed.conditions[1].value == "open"


def test_a_broken_request_is_an_error_and_not_a_filter():
    with pytest.raises(entry_query.QueryError):
        entry_query.parse("where colour = blue")
    with pytest.raises(entry_query.QueryError):
        entry_query.parse("where type = ELEPHANT")

    # A request that cannot be read returns nothing — never everything.
    assert entry_query.run("where colour = blue") == []


def test_the_request_is_written_in_a_readable_order():
    request = entry_query.build(
        "alle offenen Aufgaben zu MindUnloadDesktop",
        keywords=["MindUnloadDesktop"],
    )

    assert request.clause() == (
        "where title contains MindUnloadDesktop and type = TASK and status = open"
    )


# --- building a request from a question ------------------------------------

def test_the_type_comes_from_the_noun_of_the_question():
    assert entry_query.type_from_text("alle offenen Aufgaben") is ItemType.TASK
    assert entry_query.type_from_text("meine Ideen") is ItemType.IDEA
    assert entry_query.type_from_text("die Ziele") is ItemType.GOAL
    assert entry_query.type_from_text("die Notizen") is ItemType.NOTE
    assert entry_query.type_from_text("was steht an") is None


def test_the_state_comes_from_the_question():
    assert entry_query.status_from_text("alle offenen Aufgaben") == "open"
    assert entry_query.status_from_text("die erledigten Aufgaben") == "done"
    assert entry_query.status_from_text("die archivierten Aufgaben") == "archived"


def test_the_subject_stops_where_the_sentence_goes_on():
    """“… zu MindUnloadDesktop einen Prompt erstellen” is about the project,
    not about the rest of the line."""
    topic = entry_query.topic_from_text(
        "erstelle aus allen offenen aufgaben zu MindUnloadDesktop einen prompt"
    )

    assert topic == "MindUnloadDesktop"


# --- running a request -----------------------------------------------------

def _make_item(title, type=ItemType.TASK, done=False, **kwargs):
    item = items_service.create(type=type, title=title, **kwargs)
    if done:
        items_service.set_done(item.id, True)
    return item


def test_the_request_runs_against_the_database():
    _make_item("MindUnloadDesktop offen")
    _make_item("MindUnloadDesktop erledigt", done=True)
    _make_item("MindUnloadDesktop notiz", type=ItemType.NOTE)

    found = entry_query.run("where title contains MindUnloadDesktop and type = TASK and status = open")

    assert [item.title for item in found] == ["MindUnloadDesktop offen"]


def test_the_request_finds_the_archived_entries_too():
    item = _make_item("Alter Einkauf", type=ItemType.SHOPPING_ITEM)
    items_service.archive(item.id)

    assert entry_query.run("where title contains Alter and status = archived")
    assert not entry_query.run("where title contains Alter and status = open")


def test_a_tag_is_an_exact_tag_and_not_a_substring():
    _make_item("Mit Projekt", type=ItemType.TASK, tags=["projekt"])
    _make_item("Ohne Projekt", type=ItemType.TASK, tags=["projekte"])

    found = entry_query.run("where tags = projekt")

    assert [item.title for item in found] == ["Mit Projekt"]


def test_a_period_is_read_as_a_date():
    today = datetime.now()
    old = _make_item("Alte Aufgabe", type=ItemType.TASK, due_at=today - timedelta(days=40))
    _make_item("Neue Aufgabe", type=ItemType.TASK, due_at=today)

    found = entry_query.run(
        f"where type = TASK and due <= {(today - timedelta(days=30)).strftime('%Y-%m-%d')}"
    )

    assert [item.id for item in found] == [old.id]


# --- the example from the requirement --------------------------------------

def test_the_example_question_becomes_a_request_that_runs():
    """The example of the requirement, end to end.

    "erstelle aus allen offenen aufgaben zu MindUnloadDesktop einen prompt"
    has to end in a request that runs and returns exactly the open tasks
    about the project.
    """
    question = "erstelle aus allen offenen aufgaben zu MindUnloadDesktop einen prompt"

    _make_item("MindUnloadDesktop bauen", type=ItemType.TASK)
    _make_item("MindUnloadDesktop testen", type=ItemType.TASK, done=True)
    _make_item("MindUnloadDesktop notiz", type=ItemType.NOTE)
    _make_item("Einkaufen", type=ItemType.SHOPPING_ITEM)

    request = entry_query.build(question, keywords=["MindUnloadDesktop"])
    request, matched = entry_query.resolve(question, request)

    assert request.clause() == (
        "where title contains MindUnloadDesktop and type = TASK and status = open"
    )
    assert [item.title for item in matched] == ["MindUnloadDesktop bauen"]


def test_the_pipeline_shows_the_request_it_ran():
    """The chat shows the request — the one that ran, not a description."""
    from mindunload.pipeline import Pipeline
    from tests.conftest import FakeLlmClient

    client = FakeLlmClient({
        "ask_query": [
            __import__("mindunload.llm.schemas", fromlist=["AskQuery"]).AskQuery(
                keywords=["MindUnloadDesktop"], categories=[], tags=[], about="due",
                period_start=None, period_end=None,
            )
        ],
        "ask_answer": ["Ein Projekt."],
    })
    pipeline = Pipeline(client)

    items_service.create(title="MindUnloadDesktop bauen", type=ItemType.TASK)
    result = pipeline.process_ask("erstelle aus allen offenen aufgaben zu MindUnloadDesktop einen prompt")

    assert result["query"] == (
        "where title contains MindUnloadDesktop and type = TASK and status = open"
    )
    assert result["query_count"] == 1
    assert result["answer"] == "Ein Projekt."
