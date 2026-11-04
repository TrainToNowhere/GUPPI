"""A day of media, then gone — and only that.

Audio and screen pictures are the evidence behind a transcript, kept for one day
and then deleted while the transcript stays. Deleting is the one step that cannot
be undone, so these tests are mostly about what the sweep must *not* touch.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mindunload import paths
from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, CaptureStatus
from mindunload.services import capture as capture_service
from mindunload.services import housekeeping, screens, settings

NOW = datetime(2026, 7, 29, 8, 30)


@pytest.fixture
def folder(monkeypatch, tmp_path):
    """The recordings folder of this test, not the user's."""
    media = tmp_path / "recordings"
    media.mkdir()
    monkeypatch.setattr(paths, "recordings_dir", lambda: media)
    monkeypatch.setattr(paths, "screen_dir", lambda: media)
    return media


def _capture(
    age: timedelta,
    mode: CaptureMode = CaptureMode.MEETING,
    pictures: int = 0,
    status: CaptureStatus = CaptureStatus.DONE,
):
    """A finished capture with a real audio file and a couple of pictures."""
    path = paths.recordings_dir() / f"meeting-{age.total_seconds():.0f}.wav"
    path.write_bytes(b"RIFF....WAVE")
    capture = capture_service.enqueue("Transkript bleibt", mode, audio_path=str(path), audio_seconds=42)
    if pictures:
        shots = [
            screens.Snapshot(at=datetime.now(), text=f"Folie {index}", png=b"\x89PNG")
            for index in range(pictures)
        ]
        screens.save(capture_service._screen_key(capture_service.get(capture.id)), shots)
    _stamp(capture.id, NOW - age, status)
    return capture.id


def _stamp(capture_id: int, when: datetime, status: CaptureStatus) -> None:
    with session() as s:
        capture = s.get(Capture, capture_id)
        capture.created_at = when
        capture.status = status


def _files(folder) -> set[str]:
    return {path.name for path in folder.iterdir()}


# --- what goes ------------------------------------------------------------


def test_media_older_than_a_day_is_deleted(folder):
    capture_id = _capture(timedelta(hours=25), pictures=2)

    housekeeping.sweep(NOW)

    assert _files(folder) == set()
    assert capture_service.get(capture_id).audio_path is None


def test_the_transcript_and_the_capture_stay(folder):
    capture_id = _capture(timedelta(hours=30))

    housekeeping.sweep(NOW)

    capture = capture_service.get(capture_id)
    assert capture is not None
    assert capture.raw_text == "Transkript bleibt"
    assert capture.audio_seconds == 42  # the length is a fact about the meeting


def test_the_screen_text_survives_its_pictures(folder):
    """The text of a screenshot went into the transcript when it was taken."""
    capture_id = _capture(timedelta(hours=25), pictures=1)
    with session() as s:
        s.get(Capture, capture_id).raw_text = "Transkript bleibt\n\nScreen (09:31):\nBudget 40k"

    housekeeping.sweep(NOW)

    assert "Budget 40k" in capture_service.get(capture_id).raw_text


# --- what stays -----------------------------------------------------------


def test_a_recording_from_this_morning_stays(folder):
    _capture(timedelta(hours=2), pictures=2)

    housekeeping.sweep(NOW)

    assert len(_files(folder)) == 4  # audio, two pictures and their sidecar
    assert any(name.endswith(".wav") for name in _files(folder))


def test_a_recording_that_is_still_being_transcribed_stays(folder):
    """Old by the clock, not by meaning: whisper is still working on it."""
    _capture(timedelta(hours=30), status=CaptureStatus.TRANSCRIBING)

    housekeeping.sweep(NOW)

    assert any(name.endswith(".wav") for name in _files(folder))


def test_a_file_the_app_did_not_write_is_never_touched(folder):
    """"Configured: `recordings/` — this deletes, so it stays narrow."""
    (folder / "notes.txt").write_text("wichtig")
    (folder / "audio-quelle.flac.keep").write_text("x")
    old = NOW - timedelta(days=40)

    housekeeping.sweep(NOW)

    for name in ("notes.txt", "audio-quelle.flac.keep"):
        assert name in _files(folder)
        os.utime(folder / name, (old.timestamp(), old.timestamp()))


# --- leftovers ------------------------------------------------------------


def test_a_leftover_file_older_than_a_day_is_removed(folder):
    orphan = folder / "meeting-20260101-090000.wav"
    orphan.write_bytes(b"RIFF")
    old = NOW - timedelta(hours=30)
    os.utime(orphan, (old.timestamp(), old.timestamp()))

    removed = housekeeping.forget_orphans(NOW - housekeeping.MEDIA_MAX_AGE)

    assert removed == 1
    assert "meeting-20260101-090000.wav" not in _files(folder)


def test_a_live_recording_is_never_a_leftover(folder):
    """The file of a capture that still has it must survive its own mtime."""
    capture_id = _capture(timedelta(hours=1))
    path = Path(capture_service.get(capture_id).audio_path)
    old = NOW - timedelta(days=5)
    os.utime(path, (old.timestamp(), old.timestamp()))

    housekeeping.forget_orphans(NOW - housekeeping.MEDIA_MAX_AGE)

    assert path.name in _files(folder)
    assert capture_service.get(capture_id).audio_path == str(path)


# --- how often ------------------------------------------------------------


def test_the_first_run_always_sweeps(folder):
    assert housekeeping.is_due(NOW)


def test_a_sweep_holds_for_an_hour(folder):
    housekeeping.sweep(NOW)

    assert not housekeeping.is_due(NOW + timedelta(minutes=30))
    assert housekeeping.is_due(NOW + timedelta(hours=2))


def test_a_forgotten_timestamp_sweeps_again(folder):
    settings.set(housekeeping.LAST_SWEEP_KEY, "kein datum")

    assert housekeeping.is_due(NOW)


def test_the_sweep_counts_what_it_removed(folder):
    _capture(timedelta(hours=25), pictures=2)

    assert housekeeping.sweep(NOW) == 4  # audio, two pictures, the sidecar
