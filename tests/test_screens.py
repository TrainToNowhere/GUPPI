"""Screen snapshots during a meeting, and what becomes of them.

The pieces that can be tested without a desktop portal and without a real
screenshot: where the pictures are filed, how their text joins the transcript,
what happens to both when the recording is deleted — and that the chat only
offers the button where a snapshot makes sense.

The capture itself is measured elsewhere (portal: ~0.5 s per picture, OCR: 2 s
per 1920x1080 frame, Latin model: 12 of 12 lines of a German slide verbatim).
"""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from conftest import FakeLlmClient

from mindunload import paths
from mindunload.db.models import CaptureMode
from mindunload.i18n import t
from mindunload.pipeline import Pipeline
from mindunload.services import capture as capture_service
from mindunload.services import screens
from mindunload.services import voice
from mindunload.services.screens import Snapshot


@pytest.fixture(autouse=True)
def temp_data_dir(tmp_path, monkeypatch):
    """Pictures and sidecars go where every other file of the app would go —
    which in a test is a temporary directory, never the user's data dir."""
    from mindunload import paths

    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)


@pytest.fixture
def shot():
    return Snapshot(
        at=datetime(2026, 10, 29, 12, 31),
        text="• Gesamtbudget bleibt bei 40.000 €\n• Rabatt: 8 %",
        png=b"\x89PNG\r\n\x1a\nfake",
    )


def _recording(mode=CaptureMode.MEETING, snapshots=()):
    """A recording on disk, the way the meeting recorder makes one."""
    audio = paths.recordings_dir() / "meeting-20261029-123000.wav"
    audio.write_bytes(b"RIFF")
    return capture_service.start_recording(
        mode, audio_path=str(audio), audio_seconds=120.0, snapshots=list(snapshots)
    )


def _key(capture) -> str:
    return capture_service._screen_key(capture)


# --- where the pictures go ------------------------------------------------


def test_a_snapshot_is_written_next_to_the_recording(shot):
    capture = _recording(snapshots=[shot])

    files = sorted(p.name for p in screens.paths_of(_key(capture)))

    assert files == ["meeting-20261029-123000-screen-0.png"]


def test_the_text_of_a_snapshot_is_remembered_with_its_clock_time(shot):
    capture = _recording(snapshots=[shot])

    assert screens.count(_key(capture)) == 1
    entry = screens.stored(_key(capture))[0]
    assert entry["text"].startswith("• Gesamtbudget")
    assert entry["at"] == "2026-10-29T12:31:00"


def test_a_recording_without_snapshots_writes_nothing(shot):
    capture = _recording()

    assert screens.count(_key(capture)) == 0
    assert screens.section(_key(capture)) == ""


def test_pictures_are_deleted_with_the_recording(shot):
    capture = _recording(snapshots=[shot])
    assert screens.paths_of(_key(capture))

    capture_service.discard_recording(capture.id)

    assert screens.paths_of(_key(capture)) == []
    assert screens.count(_key(capture)) == 0


# --- what lands in the transcript ----------------------------------------


def test_the_screen_text_is_added_to_the_transcript_after_the_speech(shot):
    capture = _recording(snapshots=[shot])

    capture_service.finish_transcript(capture.id, "Ich: das Budget bleibt.\nAndere: gut.")

    text = capture_service.get(capture.id).raw_text
    assert text.startswith("Ich: das Budget bleibt.")
    assert text.index("Bildschirm (12:31):") > text.index("Andere: gut")
    assert "40.000 €" in text


def test_the_screen_block_is_marked_as_screen_and_not_as_a_speaker(shot):
    """The condensing model must not put a slide in somebody's mouth."""
    capture = _recording(snapshots=[shot])

    capture_service.finish_transcript(capture.id, "Ich: dazu Folie 3.")

    block = screens.section(_key(capture))
    assert block.startswith("Bildschirm (12:31):")
    assert "Ich:" not in block
    assert "\n• Rabatt: 8 %" in block


def test_a_recording_of_nothing_but_screens_still_carries_them(shot):
    capture = _recording(snapshots=[shot])

    capture_service.finish_transcript(capture.id, "")

    assert capture_service.get(capture.id).raw_text.startswith("Bildschirm (12:31):")


def test_several_snapshots_stay_in_the_order_they_were_taken():
    shots = [
        Snapshot(at=datetime(2026, 10, 29, 12, 31), text="Budget", png=b"a"),
        Snapshot(at=datetime(2026, 10, 29, 12, 40), text="Lieferung", png=b"b"),
    ]
    capture = _recording(snapshots=shots)

    capture_service.finish_transcript(capture.id, "Andere: weiter.")

    text = capture_service.get(capture.id).raw_text
    assert text.index("Bildschirm (12:31):") < text.index("Bildschirm (12:40):")


def test_the_transcript_reaches_the_meeting_prompt_with_the_screen_blocks(shot):
    """End to end: a snapshot taken during a recording shows up in the call."""
    capture = _recording(snapshots=[shot])
    capture_service.finish_transcript(capture.id, "Ich: das Budget bleibt bei 40k.")
    text = capture_service.get(capture.id).raw_text

    client = FakeLlmClient({"meeting_notes": ["# Budget\n\n## Zahlen\n40k"], "meeting_meta": []})
    Pipeline(client).process_meeting(text)

    feature, user = client.calls[0]
    assert feature == "meeting_notes"
    assert "Bildschirm (12:31):" in user
    assert "Rabatt: 8 %" in user


# --- the recorder ---------------------------------------------------------


def test_the_recorder_collects_snapshots_for_the_running_recording(monkeypatch, shot):
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING)
    monkeypatch.setattr(screens, "take", lambda: shot)

    assert recorder.take_snapshot() == shot
    assert recorder.snapshots == [shot]


def test_a_new_recording_starts_without_the_old_pictures(monkeypatch, shot):
    monkeypatch.setattr(voice.VoiceCapture, "_require_audio_deps", staticmethod(lambda: None))
    monkeypatch.setattr(voice.VoiceCapture, "_begin", lambda self: None)
    monkeypatch.setattr(screens, "take", lambda: shot)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING)
    recorder.take_snapshot()

    recorder.begin_recording()

    assert recorder.snapshots == []


# --- the sidecar ----------------------------------------------------------


def test_a_broken_sidecar_is_not_an_error(shot):
    capture = _recording(snapshots=[shot])
    screens.sidecar_of(_key(capture)).write_text("{nicht json")

    assert screens.stored(_key(capture)) == []
    assert screens.section(_key(capture)) == ""


def test_the_sidecar_is_json_the_next_start_can_read(shot):
    capture = _recording(snapshots=[shot])

    data = json.loads(screens.sidecar_of(_key(capture)).read_text())

    assert data[0]["path"].endswith("meeting-20261029-123000-screen-0.png")
    assert data[0]["degraded"] is False
