"""The selection on the overview — a few open entries and three answers.

The overview used to show the day's tasks and nothing else. It now also shows
a selection: up to ten open tasks, ideas and goals that turn once a day, with
three answers — done, later, archived.

The tests below pin down what belongs in the selection, how it turns, and what
the three answers do to the entry.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import selection
from guppi.web.app import create_app


def _make(title, type=ItemType.TASK, due_at=None, tags=None):
    return items_service.create(type=type, title=title, due_at=due_at, tags=tags or [])


# --- what belongs in the selection -----------------------------------------

def test_the_selection_shows_open_tasks_ideas_and_goals():
    _make("Aufgabe", ItemType.TASK)
    _make("Idee", ItemType.IDEA)
    _make("Ziel", ItemType.GOAL)

    titles = [item.title for item in selection.current()]

    assert sorted(titles) == ["Aufgabe", "Idee", "Ziel"]


def test_notes_and_appointments_belong_to_somewhere_else():
    _make("Notiz", ItemType.NOTE)
    _make("Termin", ItemType.APPOINTMENT)
    _make("Einkauf", ItemType.SHOPPING_ITEM)

    assert selection.current() == []


def test_a_done_entry_leaves_the_selection():
    item = _make("Aufgabe")
    items_service.set_done(item.id, True)

    assert selection.current() == []


def test_an_archived_entry_leaves_the_selection():
    item = _make("Aufgabe")
    items_service.archive(item.id)

    assert selection.current() == []


def test_the_selection_is_short():
    for index in range(selection.DEFAULT_LIMIT + 5):
        aged(_make(f"Aufgabe {index}"), days=8)

    assert len(selection.current()) == selection.DEFAULT_LIMIT


def test_acting_on_one_entry_keeps_the_other_entries():
    for index in range(selection.DEFAULT_LIMIT + 5):
        _make(f"Aufgabe {index}")

    before = selection.current()
    removed = before[0]
    selection.done(removed.id)
    after = selection.current()

    before_ids = [item.id for item in before]
    after_ids = [item.id for item in after]
    assert removed.id not in after_ids
    assert set(before_ids[1:]) <= set(after_ids)
    assert len(after) == selection.DEFAULT_LIMIT


# --- the turn --------------------------------------------------------------

def test_the_selection_turns_with_the_clock():
    for index in range(selection.DEFAULT_LIMIT + 6):
        _make(f"Aufgabe {index}")

    first = datetime(2026, 3, 2, 10, 0)
    later = first + timedelta(minutes=selection.ROTATION_MINUTES)

    before = [item.id for item in selection.current(first)]
    after = [item.id for item in selection.current(later)]

    assert before != after


def test_the_selection_is_the_same_inside_one_window():
    for index in range(selection.DEFAULT_LIMIT + 6):
        _make(f"Aufgabe {index}")

    first = datetime(2026, 3, 2, 10, 0)
    later = first + timedelta(hours=1)

    assert [item.id for item in selection.current(first)] == [
        item.id for item in selection.current(later)
    ]


# --- the three answers -----------------------------------------------------

def test_done_ticks_the_entry_off():
    item = _make("Aufgabe")

    selection.done(item.id)

    assert items_service.get(item.id).done is True
    assert selection.current() == []


def test_later_pushes_the_entry_out_of_the_selection():
    item = _make("Aufgabe")

    selection.later(item.id)

    assert selection.current() == []
    # It is not lost: it is still there, just not today.
    assert items_service.get(item.id) is not None
    assert items_service.get(item.id).snoozed_until is not None


def test_archive_removes_the_entry_from_every_list():
    item = _make("Aufgabe")

    selection.archive(item.id)

    assert items_service.get(item.id).archived_at is not None
    assert selection.current() == []


# --- the API ---------------------------------------------------------------

def test_the_api_answers_with_the_selection():
    aged(_make("Aufgabe"), days=8)

    with TestClient(create_app()) as client:
        data = client.get("/api/selection").json()

    assert [item["title"] for item in data["items"]] == ["Aufgabe"]
    assert data["rotates_in"] == selection.ROTATION_MINUTES


def test_the_api_lists_every_reminder():
    for index in range(selection.DEFAULT_LIMIT + 5):
        aged(_make(f"Aufgabe {index}"), days=8)

    with TestClient(create_app()) as client:
        data = client.get("/api/selection").json()

    assert len(data["items"]) == selection.DEFAULT_LIMIT + 5


def test_the_api_takes_the_three_answers():
    item = _make("Aufgabe")

    with TestClient(create_app()) as client:
        assert client.post(f"/api/selection/{item.id}/done").status_code == 200
        assert client.post(f"/api/selection/{item.id}/later").status_code == 200
        assert client.post(f"/api/selection/{item.id}/archive").status_code == 200
        assert client.post(f"/api/selection/{item.id}/explode").status_code == 400
        assert client.post("/api/selection/9999/done").status_code == 404


# --- old undated entries (the former "still relevant?") ----------------------

def aged(item, days):
    """Backdate an item — created_at/updated_at default to now on insert."""
    from guppi.db.engine import session
    from guppi.db.models import Item

    stamp = datetime.now() - timedelta(days=days)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return items_service.get(item.id)


def test_old_undated_entries_come_first():
    fresh = [_make(f"Neu {n}") for n in range(12)]
    old = aged(_make("Alte Idee", ItemType.IDEA), days=35)

    rows = selection.current()

    assert rows[0].id == old.id
    assert len(rows) == selection.DEFAULT_LIMIT
    assert len({row.id for row in rows}) == len(rows)
    assert {row.id for row in rows[1:]} <= {item.id for item in fresh}  # the rest is the daily pick


def test_an_old_entry_says_how_long_it_has_been_open():
    old = aged(_make("Alte Idee", ItemType.IDEA), days=35)
    _make("Neue Aufgabe")

    with TestClient(create_app()) as client:
        items = client.get("/api/selection").json()["items"]

    by_id = {item["id"]: item for item in items}
    assert by_id[old.id]["open_weeks"] == 5
    assert all(item["open_weeks"] is None for item in items if item["id"] != old.id)


def test_the_separate_resurface_endpoint_is_gone():
    old = aged(_make("Alte Idee", ItemType.IDEA), days=35)

    with TestClient(create_app()) as client:
        assert client.post(f"/api/resurface/{old.id}/done").status_code in (404, 405)


def test_the_reminders_say_which_entries_are_old():
    old = aged(_make("Alte Idee", ItemType.IDEA), days=35)
    fresh = _make("Neue Aufgabe")

    ages = {item.id: weeks for item, weeks in selection.current_with_age()}

    assert ages == {old.id: 5, fresh.id: None}


# --- undo of the three answers (lived in, E64) -------------------------------


import pytest


@pytest.mark.parametrize("action", ["done", "later", "archive"])
def test_each_answer_can_be_undone_to_the_exact_state_before(action):
    """The three buttons stand close together, and none said anything or could
    be taken back: a slipped click on "Archiv" made an entry vanish without a
    word. The undo restores what was — `updated_at` included, so a topic that
    was asleep does not wake up from a mistake (E4's rule)."""
    item = _make("Preisliste 2027 aktualisieren")
    before = items_service.get(item.id)

    with TestClient(create_app()) as client:
        answer = client.post(f"/api/selection/{item.id}/{action}").json()
        undone = client.post(f"/api/selection/{item.id}/undo", json=answer["before"])

    assert undone.status_code == 200
    after = items_service.get(item.id)
    assert (after.done, after.done_at, after.archived_at, after.snoozed_until, after.updated_at) == (
        before.done, before.done_at, before.archived_at, before.snoozed_until, before.updated_at)


def test_an_undo_restores_only_the_fields_of_the_answer():
    item = _make("Angebot kalkulieren")

    with TestClient(create_app()) as client:
        response = client.post(f"/api/selection/{item.id}/undo", json={"title": "anders"})

    assert response.status_code == 422
    assert items_service.get(item.id).title == "Angebot kalkulieren"


def test_the_overview_leaves_out_what_is_younger_than_a_week():
    # The user, 2026-12-02: "Liegt herum" shows everything older than 7 days —
    # an entry from this morning is not lying around yet.
    aged(_make("Von heute früh"), days=0)
    aged(_make("Sechs Tage alt"), days=6)
    week_old = aged(_make("Acht Tage alt"), days=8)

    with TestClient(create_app()) as client:
        data = client.get("/api/selection").json()

    assert [item["id"] for item in data["items"]] == [week_old.id]
