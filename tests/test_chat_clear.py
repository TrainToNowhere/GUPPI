"""Clearing the chat drops the transcript and nothing else."""

from __future__ import annotations

from workplanner.db.models import CaptureMode, CaptureStatus, ItemType
from workplanner.services import capture as capture_service
from workplanner.services import items as items_service


def _finished_capture(text: str) -> int:
    capture = capture_service.enqueue(text, CaptureMode.CAPTURE)
    from workplanner.db.engine import session
    from workplanner.db.models import Capture

    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.DONE
    return capture.id


def test_clearing_removes_the_transcript():
    _finished_capture("erste Notiz")
    _finished_capture("zweite Notiz")
    assert capture_service.history()

    removed = capture_service.clear_history()

    assert removed >= 2
    assert capture_service.history() == []


def test_what_the_chat_created_survives_the_clear():
    capture_id = _finished_capture("Backup einplanen")
    item = items_service.create(
        type=ItemType.TASK, title="Backup einplanen", source_capture_id=capture_id
    )

    capture_service.clear_history()

    survivor = items_service.get(item.id)
    assert survivor is not None, "clearing the chat deleted the user's task"
    assert survivor.source_capture_id is None, "it still points at a deleted capture"


def test_a_capture_still_being_processed_is_kept():
    capture_service.enqueue("läuft noch", CaptureMode.CAPTURE)  # stays PENDING

    capture_service.clear_history()

    assert [c.raw_text for c, _ in capture_service.history()] == ["läuft noch"]
