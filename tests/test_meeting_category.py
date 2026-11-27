"""A meeting that was recorded in an appointment is tagged with its name.

The calendar knows something the transcript does not: what this meeting *was*.
A recording that falls into the "Refinement" block is a Refinement, so its wiki
page carries that name as a tag — every Refinement is one filter away. The
category is a general area from the category list, or none.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, ChatMessage, ItemType
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import meeting as meeting_service
from guppi.services import taxonomy

START = datetime(2026, 11, 3, 9, 0)
END = START + timedelta(minutes=60)


def _appointment(title: str, start: datetime, minutes: int = 60, all_day: bool = False):
    """A calendar entry. `all_day` is a column an import sets, not a parameter of
    create(), so it goes in the way the calendar subscription does it."""
    item = items_service.create(
        type=ItemType.APPOINTMENT,
        title=title,
        due_at=start,
        end_at=None if all_day else start + timedelta(minutes=minutes),
    )
    if all_day:
        items_service.update(item.id, all_day=True)
    return items_service.get(item.id)


def _draft(start: datetime, minutes: int, category: str = "Projekt Polaris") -> int:
    """A processed meeting capture that ran from `start` for `minutes`.

    Built the way the worker builds it: the summary from the pipeline, then
    apply_filing while the capture is in hand.
    """
    capture = capture_service.start_recording(
        CaptureMode.MEETING, audio_seconds=minutes * 60
    )
    with session() as s:
        # The row is written when the audio is on disk, so its created_at is the
        # end of the recording.
        s.get(Capture, capture.id).created_at = start + timedelta(minutes=minutes)
    summary = {
        "meeting": {
            "title": "Sitzung",
            "text": "## Budget\n40k",
            "category": category,
            "tags": ["budget"],
        }
    }
    meeting_service.apply_filing(summary, capture_service.get(capture.id))
    with session() as s:
        message = ChatMessage(capture_id=capture.id, summary_json=summary)
        s.add(message)
        s.flush()
        return message.id


# --- which appointment is it? --------------------------------------------


def test_an_appointment_covering_the_recording_is_the_match():
    _appointment("Refinement", START)

    found = meeting_service.appointment_during(START + timedelta(minutes=5), END)

    assert found is not None
    assert found.title == "Refinement"


def test_an_appointment_that_started_before_the_recording_still_matches():
    """Nobody presses record on the dot."""
    _appointment("Code-Review", START - timedelta(minutes=10), minutes=60)

    found = meeting_service.appointment_during(START, END)

    assert found is not None and found.title == "Code-Review"


def test_an_appointment_that_ended_before_the_recording_does_not_match():
    _appointment("Refinement", START - timedelta(hours=3), minutes=60)

    assert meeting_service.appointment_during(START, END) is None


def test_an_empty_calendar_matches_nothing():
    assert meeting_service.appointment_during(START, END) is None


def test_a_task_due_then_is_not_an_appointment():
    items_service.create(type=ItemType.TASK, title="Angebot rausschicken", due_at=START)

    assert meeting_service.appointment_during(START, END) is None


def test_a_timed_appointment_beats_an_all_day_entry():
    """An all-day entry is the day's context, not the meeting itself."""
    _appointment("Konferenz", START.replace(hour=0), all_day=True)
    _appointment("Refinement", START)

    found = meeting_service.appointment_during(START, END)

    assert found.title == "Refinement"


def test_an_all_day_entry_is_taken_when_nothing_timed_covers_it():
    _appointment("Konferenz", START.replace(hour=0), all_day=True)

    found = meeting_service.appointment_during(START, END)

    assert found is not None and found.title == "Konferenz"


def test_the_appointment_that_began_closest_to_the_recording_wins():
    _appointment("Refinement", START - timedelta(minutes=50), minutes=120)
    _appointment("Code-Review", START + timedelta(minutes=1), minutes=60)

    found = meeting_service.appointment_during(START, END)

    assert found.title == "Code-Review"


def test_an_archived_appointment_is_gone_and_does_not_match():
    appointment = _appointment("Refinement", START)
    items_service.archive(appointment.id)

    assert meeting_service.appointment_during(START, END) is None


# --- the window of a recording -------------------------------------------


def test_the_window_runs_backwards_from_when_the_capture_was_written():
    capture = capture_service.start_recording(CaptureMode.MEETING, audio_seconds=1800)
    capture.created_at = END

    start, end = meeting_service.recorded_window(capture)

    assert end == END
    assert start == END - timedelta(minutes=30)


def test_a_recording_without_a_length_has_no_window():
    capture = capture_service.start_recording(CaptureMode.MEETING)

    assert meeting_service.recorded_window(capture) is None
    assert meeting_service.recorded_window(None) is None


# --- what the wiki entry ends up with ------------------------------------


def test_the_appointment_name_becomes_a_tag_not_the_category():
    _appointment("Refinement", START)
    work = taxonomy.categories()[0]
    message_id = _draft(START, minutes=60, category=work)

    item = meeting_service.accept(message_id)

    assert item.category == work
    assert "refinement" in item.tags


def test_an_unlisted_category_is_no_category():
    message_id = _draft(START, minutes=60, category="Projekt Polaris")

    item = meeting_service.accept(message_id)

    assert item.category is None


def test_a_capture_without_a_length_is_not_tagged_with_an_appointment():
    """No window, no calendar question — a capture without audio is not a
    recording of anything."""
    _appointment("Refinement", START)
    capture = capture_service.start_recording(CaptureMode.MEETING)  # no audio_seconds
    summary = {"meeting": {"title": "Sitzung", "text": "## Budget", "category": "Notizen"}}

    meeting_service.apply_filing(summary, capture)

    assert "refinement" not in summary["meeting"]["tags"]
    assert summary["meeting"]["category"] is None


def test_the_draft_carries_the_appointment_tag_before_it_is_accepted():
    """What the editor shows is what the page will get."""
    _appointment("Refinement", START)
    message_id = _draft(START, minutes=60)

    assert "refinement" in meeting_service.draft(message_id)["tags"]


def test_accepting_twice_keeps_the_appointment_tag():
    _appointment("Code-Review", START)
    message_id = _draft(START, minutes=60)

    first = meeting_service.accept(message_id)
    second = meeting_service.accept(message_id)

    assert "code-review" in first.tags
    assert second.tags == first.tags


def test_the_tags_of_the_page_are_not_touched_by_the_calendar():
    _appointment("Refinement", START)
    message_id = _draft(START, minutes=60)

    item = meeting_service.accept(message_id)

    assert "budget" in item.tags


# --- a meeting in an appointment is work (user wish #1461, 2026-11-27) -----------


def test_a_recording_in_an_appointment_is_filed_under_work():
    _appointment("Refinement", START)
    message_id = _draft(START, minutes=60, category="Gesundheit")

    item = meeting_service.accept(message_id)

    assert item.category == "Arbeit"
    assert item.tags[0] == "refinement"


def test_without_an_appointment_the_model_s_pick_stays():
    message_id = _draft(START, minutes=60, category="Gesundheit")

    assert meeting_service.accept(message_id).category == "Gesundheit"


def test_a_list_without_work_keeps_the_model_s_pick(monkeypatch):
    from guppi.services import settings

    settings.set("categories", "Gesundheit\nFreizeit")
    _appointment("Refinement", START)
    message_id = _draft(START, minutes=60, category="Gesundheit")

    assert meeting_service.accept(message_id).category == "Gesundheit"
