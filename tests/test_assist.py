from datetime import datetime, time, timedelta

import pytest

from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, ChatMessage, Item, ItemType
from mindunload.services import assist, capture as capture_service, items as items_service

NOW = datetime(2026, 7, 29, 8, 30)

def _capture(text: str, mode: CaptureMode, summary: dict | None = None) -> int:
    """A capture as the chat knows it: the input, and what the worker made of it."""
    capture = capture_service.enqueue(text, mode)
    if summary is not None:
        with session() as s:
            s.add(ChatMessage(capture_id=capture.id, summary_json=summary))
    return capture.id


def _stamp_capture(capture_id: int, when: datetime) -> None:
    """Move a capture to a day of its own — the row is written now, not then."""
    with session() as s:
        s.get(Capture, capture_id).created_at = when


def _stamp_item(item_id: int, **when) -> None:
    """Same for an entry: `update` stamps done_at with the real clock."""
    with session() as s:
        item = s.get(Item, item_id)
        for field, value in when.items():
            setattr(item, field, value)



def _section(data: str, heading: str) -> str:
    """The lines under one heading of the briefing data block."""
    block = data.split(f"{heading}:\n", 1)[1]
    return block.split("\n\n", 1)[0]


def test_today_data_lists_open_tasks_goals_and_ideas():
    items_service.create(ItemType.APPOINTMENT, "Standup", due_at=NOW.replace(hour=9))
    items_service.create(ItemType.TASK, "Report abgeben", due_at=NOW.replace(hour=17))
    items_service.create(ItemType.TASK, "Doku aufräumen", due_at=NOW + timedelta(days=4))
    items_service.create(ItemType.GOAL, "Zertifizierung abschließen")
    items_service.create(ItemType.IDEA, "Newsletter starten")

    data = assist._today_data(NOW)

    assert "Standup" in _section(data, "Today's appointments")
    assert "Report abgeben" in _section(data, "Due/overdue tasks")
    assert "Doku aufräumen" in _section(data, "Other open tasks")
    assert "Zertifizierung abschließen" in _section(data, "Open goals")
    assert "Newsletter starten" in _section(data, "Ideas")


def test_today_data_lists_every_entry_only_once():
    old = NOW - timedelta(days=10)
    idea = items_service.create(ItemType.IDEA, "Blog aufsetzen")
    task = items_service.create(ItemType.TASK, "Ablage sortieren")
    items_service.update(idea.id, created_at=old)
    items_service.update(task.id, created_at=old)

    data = assist._today_data(NOW)

    assert "Blog aufsetzen" in _section(data, "Backlog candidates")
    assert "Ablage sortieren" in _section(data, "Backlog candidates")
    assert data.count("Blog aufsetzen") == 1
    assert data.count("Ablage sortieren") == 1


def test_today_data_skips_done_and_snoozed_entries():
    done = items_service.create(ItemType.TASK, "Erledigte Aufgabe")
    snoozed = items_service.create(ItemType.IDEA, "Später-Idee")
    items_service.update(done.id, done=True)
    items_service.update(snoozed.id, snoozed_until=NOW + timedelta(days=3))

    data = assist._today_data(NOW)

    assert "Erledigte Aufgabe" not in data
    assert "Später-Idee" not in data


# --- the look back at yesterday -------------------------------------------


def _yesterday(hour: int = 10, minute: int = 0) -> datetime:
    """A moment on the day before NOW — not NOW minus a day plus hours, which
    would land on the wrong day for anything after 15:30."""
    return datetime.combine(NOW.date() - timedelta(days=1), time(hour, minute))


def test_the_review_lists_what_was_finished_yesterday():
    task = items_service.create(ItemType.TASK, "Angebot Bender verschicken")
    items_service.update(task.id, done=True)
    _stamp_item(task.id, done_at=_yesterday(17))

    data = assist._review_data(NOW)

    assert "Angebot Bender verschicken" in _section(data, "Finished yesterday")


def test_the_review_lists_what_arrived_yesterday():
    idea = items_service.create(ItemType.IDEA, "Kundenabend im Herbst")
    items_service.update(idea.id, created_at=_yesterday(9))

    data = assist._review_data(NOW)

    assert "Kundenabend im Herbst" in _section(data, "Added yesterday")


def test_an_entry_finished_and_added_yesterday_appears_once():
    """The same entry under two headings reads as two pieces of work."""
    task = items_service.create(ItemType.TASK, "Zertifikat verlängern")
    items_service.update(task.id, done=True)
    _stamp_item(task.id, created_at=_yesterday(9), done_at=_yesterday(16))

    data = assist._review_data(NOW)

    assert data.count("Zertifikat verlängern") == 1
    assert "Zertifikat verlängern" in _section(data, "Finished yesterday")


def test_the_review_ignores_the_day_before_yesterday():
    old = NOW - timedelta(days=3)
    task = items_service.create(ItemType.TASK, "Alte Sache")
    items_service.update(task.id, done=True)
    _stamp_item(task.id, done_at=old)

    data = assist._review_data(NOW)

    assert "Alte Sache" not in data


def test_the_review_says_what_a_capture_was_about():
    capture_id = _capture(
        "Budget für das Q4-Angebot liegt bei 40.000 Euro",
        CaptureMode.CAPTURE,
        {"answer": "Eine Notiz angelegt."},
    )
    _stamp_capture(capture_id, _yesterday(14))

    data = assist._review_data(NOW)

    line = _section(data, "Dictations, questions and meetings of the day")
    assert "14:00" in line
    assert "Budget für das Q4-Angebot" in line


def test_a_meeting_is_its_title_not_its_transcript():
    capture_id = _capture(
        "äh also wir haben da lange geredet über dies und das",
        CaptureMode.MEETING,
        {"meeting": {"title": "Daily Team Trinity", "text": "Viele Worte."}},
    )
    _stamp_capture(capture_id, _yesterday(9))

    data = assist._review_data(NOW)

    assert "Daily Team Trinity" in data
    assert "lange geredet" not in data


def test_one_capture_is_not_shortened():
    """The look-back is asked to show what was said, not a preview of it."""
    text = "Wort " * 400
    _stamp_capture(_capture(text, CaptureMode.RESEARCH), _yesterday(11))

    data = assist._review_data(NOW)

    assert text.strip() in data


def test_a_busy_day_is_shown_in_full():
    for index in range(30):
        capture_id = _capture(f"Notiz {index}", CaptureMode.CAPTURE)
        _stamp_capture(capture_id, _yesterday(8) + timedelta(minutes=index))

    data = assist._review_data(NOW)

    for index in range(30):
        assert f"Notiz {index}" in data
    assert "not listed" not in data


def test_plain_text_removes_markdown_but_keeps_every_bullet():
    text = "## Gestern\n- **Angebot** raus\n- Kundenabend\n\n## Heute\n- 09:00 Standup"

    plain = assist.plain_text(text)

    assert plain == "Gestern:\n• Angebot raus\n• Kundenabend\nHeute:\n• 09:00 Standup"


def test_the_briefing_asks_for_all_the_data_it_was_given():
    class Recorder:
        def __init__(self):
            self.context = None

        def generate(self, feature, system, user, model, think=False, on_token=None, num_ctx=None):
            self.context = num_ctx
            return "## Heute\n- Standup"

    client = Recorder()
    assist.briefing_text(client, NOW)

    assert client.context >= assist.BRIEFING_ANSWER_TOKENS


def test_an_empty_yesterday_says_nothing_rather_than_inventing_one():
    data = assist._review_data(NOW)

    assert "Finished yesterday:\n(none)" in data
    assert "Added yesterday:\n(none)" in data


def test_the_briefing_data_holds_the_review_and_the_day():
    data = assist._briefing_data(NOW)

    assert "Yesterday (" in data
    assert "Today's appointments:" in data
    assert data.index("Yesterday (") < data.index("Today's appointments:")


def test_an_empty_briefing_is_a_failure_not_a_message():
    """A blank briefing would be stored, shown on the dashboard and notified as
    an empty notification. Raising lets the caller try again instead."""

    class Silent:
        def generate(self, *args, **kwargs):
            return "   "

    with pytest.raises(RuntimeError):
        assist.briefing_text(Silent(), NOW)
