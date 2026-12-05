"""A pending capture knows how many wait ahead of it — the chat says "in the queue"
instead of "processing" for one that is not being worked on (found in E79: a second
capture behind a waiting one claimed to be processed)."""

from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, CaptureStatus
from guppi.services import capture as capture_service
from guppi.web import serializers


def _set(capture_id: int, status: CaptureStatus) -> None:
    with session() as s:
        s.get(Capture, capture_id).status = status


def test_nothing_ahead_of_the_first():
    first = capture_service.enqueue("a")
    assert capture_service.ahead(first.id) == 0


def test_pending_and_processing_captures_count_across_modes():
    first = capture_service.enqueue("a", CaptureMode.ASK)
    second = capture_service.enqueue("b")
    third = capture_service.enqueue("c")
    _set(first.id, CaptureStatus.PROCESSING)
    assert capture_service.ahead(third.id) == 2
    assert capture_service.ahead(second.id) == 1


def test_finished_failed_and_transcribing_ones_do_not_count():
    done = capture_service.enqueue("a")
    failed = capture_service.enqueue("b")
    talking = capture_service.enqueue("c")
    mine = capture_service.enqueue("d")
    _set(done.id, CaptureStatus.DONE)
    _set(failed.id, CaptureStatus.FAILED)
    _set(talking.id, CaptureStatus.TRANSCRIBING)
    assert capture_service.ahead(mine.id) == 0


def test_the_chat_sees_the_number_only_for_a_pending_capture():
    first = capture_service.enqueue("a")
    second = capture_service.enqueue("b")
    with session() as s:
        assert serializers.capture(s.get(Capture, second.id))["ahead"] == 1
    _set(second.id, CaptureStatus.DONE)
    with session() as s:
        assert serializers.capture(s.get(Capture, second.id))["ahead"] == 0
        assert serializers.capture(s.get(Capture, first.id))["ahead"] == 0


def test_a_recording_being_transcribed_reports_how_far_it_is():
    # The share was computed all along (voice._set_progress) but no view read it since the web UI
    # replaced the desktop one; a long meeting showed a bare spinner for ten minutes (2026-12-03).
    from guppi.services import voice

    capture = capture_service.enqueue("", CaptureMode.MEETING)
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.TRANSCRIBING
    voice._set_progress(capture.id, 0.42)
    try:
        with session() as s:
            assert serializers.capture(s.get(Capture, capture.id))["progress"] == 0.42
    finally:
        voice._clear_progress(capture.id)
    with session() as s:
        assert serializers.capture(s.get(Capture, capture.id))["progress"] is None
