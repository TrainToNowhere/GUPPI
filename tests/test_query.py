"""The backend request behind a question.

A question about the entries ("erstelle aus allen offenen Aufgaben zu
GUPPI einen Prompt") used to be answered from a period and a few
keywords. The request the app actually ran was invisible — and it did not
exist: the answer came from the model's summary of the data block.

These tests pin down the request language (parse, run, build) and the example
from the requirement: the question has to end in a request that runs and
returns the entries it names.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import query as entry_query


# --- the language ----------------------------------------------------------

def test_a_request_is_read_back():
    parsed = entry_query.parse("where title contains GUPPI and type = NOTE")

    assert [(c.field, c.op, c.value) for c in parsed.conditions] == [
        ("title", "contains", "GUPPI"),
        ("type", "=", "NOTE"),
    ]


def test_the_request_reads_quoted_texts():
    parsed = entry_query.parse('where title contains "GUPPI" and status = open')

    assert parsed.conditions[0].value == "GUPPI"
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
        "alle offenen Aufgaben zu GUPPI",
        keywords=["GUPPI"],
    )

    assert request.clause() == (
        "where text contains GUPPI and type = TASK and status = open"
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
    """“… zu GUPPI einen Prompt erstellen” is about the project,
    not about the rest of the line."""
    topic = entry_query.topic_from_text(
        "erstelle aus allen offenen aufgaben zu GUPPI einen prompt"
    )

    assert topic == "GUPPI"


# --- running a request -----------------------------------------------------

def _make_item(title, type=ItemType.TASK, done=False, **kwargs):
    item = items_service.create(type=type, title=title, **kwargs)
    if done:
        items_service.set_done(item.id, True)
    return item


def test_the_request_runs_against_the_database():
    _make_item("GUPPI offen")
    _make_item("GUPPI erledigt", done=True)
    _make_item("GUPPI notiz", type=ItemType.NOTE)

    found = entry_query.run("where text contains GUPPI and type = TASK and status = open")

    assert [item.title for item in found] == ["GUPPI offen"]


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

    "erstelle aus allen offenen aufgaben zu GUPPI einen prompt"
    has to end in a request that runs and returns exactly the open tasks
    about the project.
    """
    question = "erstelle aus allen offenen aufgaben zu GUPPI einen prompt"

    _make_item("GUPPI bauen", type=ItemType.TASK)
    _make_item("GUPPI testen", type=ItemType.TASK, done=True)
    _make_item("GUPPI notiz", type=ItemType.NOTE)
    _make_item("Einkaufen", type=ItemType.SHOPPING_ITEM)

    request = entry_query.build(question, keywords=["GUPPI"])
    request, matched = entry_query.resolve(question, request)

    assert request.clause() == (
        "where text contains GUPPI and type = TASK and status = open"
    )
    assert [item.title for item in matched] == ["GUPPI bauen"]


def test_the_pipeline_shows_the_request_it_ran():
    """The chat shows the request — the one that ran, not a description."""
    from guppi.pipeline import Pipeline
    from conftest import FakeLlmClient

    client = FakeLlmClient({
        "ask_query": [
            __import__("guppi.llm.schemas", fromlist=["AskQuery"]).AskQuery(
                keywords=["GUPPI"], categories=[], tags=[], about="due",
                period_start=None, period_end=None,
            )
        ],
        "ask_answer": ["Ein Projekt."],
    })
    pipeline = Pipeline(client)

    items_service.create(title="GUPPI bauen", type=ItemType.TASK)
    result = pipeline.process_ask("erstelle aus allen offenen aufgaben zu GUPPI einen prompt")

    assert result["query"] == (
        "where text contains GUPPI and type = TASK and status = open"
    )
    assert result["query_count"] == 1
    assert result["answer"] == "Ein Projekt."


# --- a subject is found wherever the entry names it --------------------------

def test_a_subject_is_found_in_category_tags_and_notes_not_only_the_title():
    """"offene Aufgaben zum Thema MindUnload" found only the tasks with the word
    in their title; one filed under the category or carrying the tag is just as
    much about it."""
    _make_item("API definieren", category="MindUnloadDesktop")
    _make_item("Backlog sortieren", tags=["mindunload"])
    _make_item("Release", notes="Für MindUnload 1.0")
    _make_item("Steuer", category="Finanzen")

    found = entry_query.run("where text contains mindunload and type = TASK and status = open")

    assert sorted(item.title for item in found) == ["API definieren", "Backlog sortieren", "Release"]


def test_a_short_word_is_a_word_of_its_own():
    """"KI" in the wiki must not find every note about "Kinder" or a "Kickoff"."""
    _make_item("KI-Agenten bauen", type=ItemType.NOTE)
    _make_item("Notiz", type=ItemType.NOTE, notes="Was eine KI kann")
    _make_item("Kinderarzt", type=ItemType.NOTE)
    _make_item("Kickoff", type=ItemType.NOTE, notes="Wiki pflegen")

    found = entry_query.run("where text contains KI and type = NOTE")

    assert sorted(item.title for item in found) == ["KI-Agenten bauen", "Notiz"]


def test_search_words_are_alternatives():
    """A subject and its variant name the same thing; asking for both at once
    found only the entries that say it twice."""
    _make_item("KI im Alltag", type=ItemType.NOTE)
    _make_item("Künstliche Intelligenz erklärt", type=ItemType.NOTE)

    request = entry_query.build(
        "habe ich im wiki etwas zu KI?", keywords=["KI", "künstliche Intelligenz"]
    )

    assert request.clause() == 'where text contains KI | "künstliche Intelligenz" and type = NOTE'
    assert len(entry_query.run(request)) == 2
    assert entry_query.parse(request.clause()) == request


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("welche offenen aufgaben gibt es zum thema mindunload", "mindunload"),
        ("habe ich im wiki etwas zu KI abgespeichert?", "KI"),
        ("erstelle aus allen offenen aufgaben zum thema mindunload einen prompt", "mindunload"),
        ("was gibt es zu Stadtwerke Kickoff", "Stadtwerke Kickoff"),
    ],
)
def test_the_subject_is_read_without_its_filler_words(question, topic):
    assert entry_query.topic_from_text(question) == topic


def test_kind_and_state_words_are_no_subject():
    """A model that puts "Aufgaben" into the keywords must not narrow the
    request to entries that contain the word "Aufgaben"."""
    request = entry_query.build("offene aufgaben zu GUPPI", keywords=["Aufgaben", "offen", "GUPPI"])

    assert request.clause() == "where text contains GUPPI and type = TASK and status = open"


def test_an_entry_of_another_kind_or_state_is_not_part_of_the_answer():
    request = entry_query.parse("where text contains GUPPI and type = TASK and status = open")
    open_task = _make_item("GUPPI offen")
    done_task = _make_item("GUPPI fertig", done=True)
    note = _make_item("GUPPI Notiz", type=ItemType.NOTE)

    assert entry_query.holds_kind_and_state(open_task, request)
    assert not entry_query.holds_kind_and_state(items_service.get(done_task.id), request)
    assert not entry_query.holds_kind_and_state(note, request)


def test_a_known_tag_without_the_word_tag_is_only_a_subject():
    """"habe ich im Wiki etwas zu KI?" — KI is also a tag here, and reading it
    as one hid every note about KI that does not carry the tag."""
    from conftest import FakeLlmClient
    from guppi.llm.schemas import AskQuery
    from guppi.pipeline import Pipeline

    _make_item("Prompting-Tricks", type=ItemType.NOTE, tags=["KI"])
    _make_item("Modelle im Vergleich", type=ItemType.NOTE, notes="Welche KI für Code?")
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["KI"])], "ask_answer": ["Antwort"]})

    result = Pipeline(client).process_ask("habe ich im wiki etwas zu KI abgespeichert?")

    data = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Prompting-Tricks" in data and "Modelle im Vergleich" in data
    assert result["query"] == "where text contains KI and type = NOTE"
    assert result["query_count"] == 2


def test_a_percent_or_underscore_is_text_and_not_a_wildcard():
    _make_item("Rabatt 50% Aktion")
    _make_item("Rabatt 500 Aktion")
    _make_item("snake_case Name")
    _make_item("snakeXcase Name")

    assert [i.title for i in entry_query.run('where title contains "50%"')] == ["Rabatt 50% Aktion"]
    assert [i.title for i in entry_query.run("where text contains snake_case")] == ["snake_case Name"]
    assert [i.title for i in entry_query.run('where text contains "0% A"')] == ["Rabatt 50% Aktion"]


def test_a_category_is_matched_exactly_and_not_as_a_pattern():
    _make_item("A", category="Arbeit")
    _make_item("B", category="Arbeitsrecht")
    _make_item("C", category="Wiki_1")
    _make_item("D", category="WikiX1")

    assert [i.title for i in entry_query.run("where category = Arbeit")] == ["A"]
    assert [i.title for i in entry_query.run("where category = arbeit")] == ["A"]
    assert [i.title for i in entry_query.run("where category = Wiki_1")] == ["C"]
    assert [i.title for i in entry_query.run("where category = %")] == []


# Found by using the app (2026-11-23): "Was steht diese Woche an?" listed a task
# ticked off a minute earlier — "anstehen" means what is still open.
@pytest.mark.parametrize(
    "text",
    ["Was steht diese Woche an?", "Was steht morgen an", "Welche Termine stehen an?", "anstehende Aufgaben",
     "what is coming up this week"],
)
def test_what_is_coming_up_is_what_is_open(text):
    from guppi.services.query import status_from_text

    assert status_from_text(text) == "open"


def test_a_closed_question_is_not_taken_for_an_open_one():
    from guppi.services.query import status_from_text

    assert status_from_text("Was habe ich diese Woche erledigt?") == "done"
    assert status_from_text("Was ist am Donnerstag?") is None
    # Review 2026-11-23: "steht … an" only as the closing phrase of the question.
    assert status_from_text("Was steht in meinen Notizen über den Anruf an Frau Berger?") is None
