"""The open tasks in the chat, and the prompt made of them.

Both are lookups, so the tests are about exactness: what counts as a question
about the list (and what must stay a capture or a command), which tasks are
open, and whether the prompt carries what a model needs to work on them. The
worker goes through this module *instead of* a model — that is the point — so
one test also pins that no model is called.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.models import ItemType, Priority
from guppi.llm import prompts
from guppi.services import items as items_service
from guppi.services import tasklist

NOW = datetime(2026, 10, 28, 15, 0)


def _task(title: str, **fields):
    return items_service.create(ItemType.TASK, title, **fields)


# --- what counts as a question --------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "offene Aufgaben",
        "Welche offenen Aufgaben habe ich?",
        "Welche Aufgaben habe ich?",
        "Was sind meine Aufgaben?",
        "meine aufgaben",
        "Zeig mir bitte alle offenen Aufgaben",
        "meine offenen aufgaben",
        "Aufgabenliste",
        "Aufgabenübersicht bitte",
        "Todo-Liste",
        "Was steht noch an?",
        "Was muss ich noch tun?",
        "Was ist offen?",
        "which tasks are still open?",
        "all open tasks",
        "what's still open?",
    ],
)
def test_a_question_about_the_list_is_recognized(text: str):
    assert tasklist.parse_request(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        # A capture: an entry about to be created, not a question.
        "aufgabe: Angebot kalkulieren",
        "Termin: morgen 14:00 Kickoff",
        # A command over the list, not a question about it.
        "alle aufgaben auf erledigt setzen",
        "offene aufgaben löschen",
        "aufgaben erledigen",
        # A statement, not a question.
        "Die Aufgaben sind erledigt",
        "Die Aufgaben für morgen",
        "Erstelle eine Aufgabe: Angebot kalkulieren",
        # A note that merely mentions the words — it must stay a note.
        "Notiz: In der Besprechung ging es um offene Aufgaben",
        "In der Besprechung ging es um offene Aufgaben und Termine",
        # Too long to be a question about the list.
        "offene aufgaben " + "und noch ganz viel mehr text der einfach weiterläuft " * 3,
        "",
    ],
)
def test_anything_else_stays_what_it_is(text: str):
    assert tasklist.parse_request(text) is None


def test_a_topic_narrows_the_list():
    """"offene aufgaben zu stadtwerke" is the single-task question."""
    assert tasklist.parse_request("Offene Aufgaben zu Stadtwerke").needle == "Stadtwerke"
    assert (
        tasklist.parse_request("zeig mir offene aufgaben zum thema stadtwerke").needle
        == "stadtwerke"
    )


@pytest.mark.parametrize(
    "text",
    [
        "Welche offenen Aufgaben habe ich für morgen?",
        "What is due this week?",
        "What's due today?",
        "Which tasks are open for tomorrow?",
        "Welche Aufgaben sind diese Woche offen?",
        "offene Aufgaben bis Freitag",
        "Meine Aufgaben am Montag?",
    ],
)
def test_a_question_with_a_span_goes_to_the_ask_path(text: str):
    """The lookup knows no period: it answered "this week" with the whole list,
    December included (E80). The Ask path reads the period."""
    assert tasklist.parse_request(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Welche Aufgaben zum Wochenbericht sind offen?",
        "Welche Aufgaben zum Montagsmeeting sind offen?",
        # Names, not days (review of E79/E80).
        "open tasks monday.com",
        "offene Aufgaben Montag-Sync",
    ],
)
def test_a_day_inside_a_word_is_no_span(text: str):
    assert tasklist.parse_request(text) is not None


def test_an_article_is_dropped_from_the_topic():
    assert tasklist.parse_request("offene aufgaben zum Stadtwerke Kickoff").needle == "Stadtwerke Kickoff"


# --- which tasks are open --------------------------------------------------


def test_done_and_archived_tasks_are_not_open():
    _task("Offen")
    items_service.set_done(_task("Gerade abgehakt").id, True)
    items_service.archive(_task("Archiviert").id)

    assert [i.title for i in tasklist.open_tasks(now=NOW)] == ["Offen"]


def test_a_freshly_ticked_off_task_is_not_open_either():
    """The lists keep an entry done in the last 24 h (the hide rule); "open"
    is the one thing it is not."""
    items_service.set_done(_task("Heute erledigt").id, True)

    assert tasklist.open_tasks(now=datetime.now()) == []


def test_a_snoozed_task_is_still_open():
    """"Später" on a reminder postpones the reminder, not the task: the task list
    shows it, and the question about the open tasks has to find it too."""
    later = _task("Später")
    items_service.update(later.id, snoozed_until=datetime.now() + timedelta(days=2))

    assert [item.title for item in tasklist.open_tasks(now=datetime.now())] == ["Später"]


def test_dated_tasks_come_before_undated_ones():
    _task("Ohne Frist")
    _task("Übermorgen", due_at=datetime.now() + timedelta(days=2))
    _task("Morgen", due_at=datetime.now() + timedelta(days=1))

    assert [i.title for i in tasklist.open_tasks(now=datetime.now())] == [
        "Morgen",
        "Übermorgen",
        "Ohne Frist",
    ]


# --- the answer ------------------------------------------------------------


def test_the_summary_lists_the_open_tasks_and_their_prompt():
    _task(
        "Angebot kalkulieren",
        due_at=datetime(2026, 10, 30, 15, 0),
        priority=Priority.HIGH,
        category="Stadtwerke",
        tags=["kunde"],
        notes="Preise prüfen",
    )
    _task("Kickoff vorbereiten")

    summary = tasklist.summary(tasklist.Request(), now=NOW)

    assert summary["tasks"]["shown"] == 2
    assert summary["tasks"]["total"] == 2
    assert [item["title"] for item in summary["tasks"]["items"]] == [
        "Angebot kalkulieren",
        "Kickoff vorbereiten",
    ]
    # Asking a question changes nothing — the chat hides undo when nothing was
    # created or applied, and that must hold here too.
    assert summary["created"] == [] and summary["applied"] == []


def test_the_prompt_carries_what_a_model_needs():
    _task(
        "Angebot kalkulieren",
        due_at=datetime(2026, 10, 30, 15, 0),
        priority=Priority.HIGH,
        category="Stadtwerke",
        tags=["kunde"],
        notes="Preise prüfen",
    )

    prompt = tasklist.summary(tasklist.Request(), now=NOW)["tasks"]["prompt"]

    # ISO date with its weekday: the form every other model input uses, because
    # a local date format is what a model gets wrong (lesson learned #3).
    assert prompts.format_date(datetime(2026, 10, 30, 15, 0)) in prompt
    assert "15:00" in prompt
    assert "priority HIGH" in prompt
    assert "category Stadtwerke" in prompt
    assert "tags kunde" in prompt
    assert "Preise prüfen" in prompt
    assert "1. **Angebot kalkulieren**" in prompt  # numbered: a model can say "task 1"
    assert prompt.rstrip().endswith(".")  # and it ends with what to do


def test_a_task_without_a_date_says_so_instead_of_leaving_it_out():
    _task("Irgendwann")

    prompt = tasklist.summary(tasklist.Request(), now=NOW)["tasks"]["prompt"]

    assert tasklist.t("tasks.prompt.no_due") in prompt


def test_long_notes_are_cut_so_the_tasks_stay_in_the_window():
    _task("Wiki", notes="x" * 2000)

    prompt = tasklist.summary(tasklist.Request(), now=NOW)["tasks"]["prompt"]

    assert "…" in prompt
    assert len(prompt) < 1200


def test_an_empty_list_makes_no_prompt():
    """A prompt over nothing asks a model to plan nothing."""
    summary = tasklist.summary(tasklist.Request(), now=NOW)

    assert summary["tasks"]["shown"] == 0
    assert summary["tasks"]["items"] == []
    assert summary["tasks"]["prompt"] == ""
    assert tasklist.empty_line(summary["tasks"]) == tasklist.t("tasks.empty")


def test_a_narrowed_list_counts_what_it_shows():
    _task("Angebot kalkulieren", category="Stadtwerke")
    _task("Kickoff vorbereiten")

    summary = tasklist.summary(tasklist.Request(needle="stadtwerke"), now=NOW)

    assert summary["tasks"]["shown"] == 1
    assert summary["tasks"]["total"] == 2
    assert tasklist.count_line(summary["tasks"]) == tasklist.t(
        "tasks.count.filtered", shown=1, total=2
    )


def test_a_full_list_is_counted_as_a_whole():
    """"7 von 7" is noise; a full list says "7 offene Aufgaben" and no more."""
    _task("Eine")
    _task("Noch eine")

    summary = tasklist.summary(tasklist.Request(), now=NOW)

    assert tasklist.count_line(summary["tasks"]) == tasklist.t("tasks.count.all", n=2)


# --- the prompt request -------------------------------------------------------

def test_a_prompt_request_is_the_list_as_a_prompt():
    """"Erstelle aus allen offenen Aufgaben … einen Prompt" asks for the same
    list; it went to the model instead and came back as something else."""
    request = tasklist.parse_request(
        "erstelle aus allen offenen aufgaben zum thema mindunload einen prompt, "
        "den ich im nachgang an eine ki übergeben kann"
    )

    assert request is not None
    assert request.needle == "mindunload"


def test_creating_a_task_is_still_a_new_task():
    assert tasklist.parse_request("Erstelle eine Aufgabe: offene Aufgaben prüfen") is None


def test_a_short_topic_is_matched_as_a_word(monkeypatch):
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    items_service.create(type=ItemType.TASK, title="KI-Prompt schreiben")
    items_service.create(type=ItemType.TASK, title="Kickoff vorbereiten")

    result = tasklist.summary(tasklist.Request(needle="KI"))

    assert [item["title"] for item in result["tasks"]["items"]] == ["KI-Prompt schreiben"]
