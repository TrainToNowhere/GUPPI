"""The morning briefing — yesterday in full, today without the ballast.

The briefing had grown into a wall: "Heute" listed every open task, every
idea and the whole backlog, so the part of the briefing that is read in the
morning was the part with nothing to do in it.

The rules now:

* "Gestern" keeps everything — every finished entry, every added entry, every
  recording of the day. That is what happened, and it is what the day is read
  against;
* "Heute" carries the appointments, what is due or overdue, and the goals the
  day could pay into — nothing else;
* "Fokus" is at most two bullets, and only when the data names them.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from conftest import FakeLlmClient

from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, ItemType
from mindunload.services import agenda, assist, items as items_service


NOW = datetime(2026, 3, 3, 7, 30)  # a Tuesday morning
YESTERDAY = datetime(2026, 3, 2, 10, 0)


def _entry(title, item_type=ItemType.TASK, due_at=None, done_at=None, created_at=None):
    item = items_service.create(type=item_type, title=title, due_at=due_at)
    with session() as s:
        stored = s.get(type(item), item.id)
        if done_at is not None:
            stored.done = True
            stored.done_at = done_at
        if created_at is not None:
            stored.created_at = created_at
        s.flush()
    return item


def _capture(text, created_at):
    with session() as s:
        capture = Capture(
            raw_text=text,
            mode=CaptureMode.CAPTURE,
            created_at=created_at,
        )
        s.add(capture)
        s.flush()
        return capture.id


# --- yesterday stays whole -------------------------------------------------

def test_yesterday_keeps_every_finished_entry():
    for index in range(3):
        _entry(f"Fertig {index}", done_at=YESTERDAY)

    data = assist._review_data(NOW)

    for index in range(3):
        assert f"Fertig {index}" in data


def test_yesterday_keeps_every_added_entry():
    for index in range(3):
        _entry(f"Neu {index}", created_at=YESTERDAY)

    data = assist._review_data(NOW)

    for index in range(3):
        assert f"Neu {index}" in data


def test_yesterday_keeps_every_recording():
    _capture("Notiz aus dem Gespräch", YESTERDAY)
    _capture("Frage an den Lieferanten", YESTERDAY)

    data = assist._review_data(NOW)

    assert "Notiz aus dem Gespräch" in data
    assert "Frage an den Lieferanten" in data


def test_an_entry_that_was_added_and_finished_yesterday_is_listed_once():
    _entry("Angebot fertig", done_at=YESTERDAY, created_at=YESTERDAY)

    data = assist._review_data(NOW)

    assert data.count("Angebot fertig") == 1


# --- today is relieved -----------------------------------------------------

def test_today_carries_the_appointments_and_what_is_due():
    meeting = datetime.combine(NOW.date(), time(14, 0))
    _entry("Meeting mit Weber", ItemType.APPOINTMENT, due_at=meeting)
    _entry("Angebot schreiben", ItemType.TASK, due_at=NOW)

    data = assist._today_data(NOW, focus=True)

    assert "Meeting mit Weber" in data
    assert "Angebot schreiben" in data


def test_today_leaves_out_the_open_tasks_without_a_date():
    _entry("Wohnung putzen", ItemType.TASK)

    data = assist._today_data(NOW, focus=True)

    assert "Wohnung putzen" not in data


def test_today_leaves_out_the_ideas_and_the_backlog():
    _entry("Neue Idee", ItemType.IDEA)
    _entry("Alte Schublade", ItemType.TASK, created_at=NOW - timedelta(days=90))

    data = assist._today_data(NOW, focus=True)

    assert "Neue Idee" not in data
    assert "Alte Schublade" not in data


def test_today_keeps_the_goals_in_reach():
    _entry("Angebot für Bender", ItemType.GOAL)

    data = assist._today_data(NOW, focus=True)

    assert "Angebot für Bender" in data


def test_today_names_at_most_three_goals():
    for index in range(6):
        _entry(f"Ziel {index}", ItemType.GOAL)

    data = assist._today_data(NOW, focus=True)

    assert sum(f"Ziel {index}" in data for index in range(6)) == assist.FOCUS_GOALS


# --- the prompt ------------------------------------------------------------

def test_the_prompt_keeps_yesterday_and_relieves_today():
    from mindunload.llm import prompts

    text = prompts.load("briefing", with_language_rule=False)

    assert "Gestern" in text
    assert "Heute" in text
    assert "Fokus" in text
    # Yesterday is not shortened.
    assert "every finished entry" in text
    # Today is not padded.
    assert "only what belongs to today" in text
    # The focus is at most two bullets.
    assert "at most two bullets" in text


def test_the_briefing_asks_the_model_with_the_focused_day():
    client = FakeLlmClient({"briefing": ["## Gestern\n- etwas"]})
    assist.briefing_text(client, NOW)

    user_message = next(user for feature, user in client.calls if feature == "briefing")

    assert "Yesterday" in user_message
    assert "Today's appointments" in user_message
    assert "Open goals" in user_message
    # The relieved day does not carry the backlog any more.
    assert "Backlog" not in user_message
    assert "Open tasks" not in user_message
