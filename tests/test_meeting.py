"""Recorded meetings: transcript in, wiki draft out, nothing written by itself.

The rules the feature stands on: the whole transcript goes to the model in one
call, the result is a *draft* (no entry is created behind the user's back), the
draft is editable and only `accept()` files it — as a note, which is what the
wiki is made of. The recording itself is kept, so a bubble can play back what
was actually said.
"""

from __future__ import annotations

import wave
from datetime import datetime

import pytest
from conftest import FakeLlmClient

from mindunload import worker
from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, ItemType
from mindunload.pipeline import Pipeline, split_title
from mindunload.services import capture as capture_service
from mindunload.services import items as items_service
from mindunload.services import meeting as meeting_service

PAGE = """# Sprint-Planung Q3

## Budget
Das Budget bleibt bei 40k.

## Aufgaben
- Anna: Angebot bis Freitag
"""

TRANSCRIPT = "also guten morgen erstmal wie war euer wochenende ähm also das budget bleibt bei 40k"


def _client(page: str = PAGE) -> FakeLlmClient:
    return FakeLlmClient({"meeting_notes": [page]})


# --- the summarizing call --------------------------------------------------


def test_the_whole_transcript_goes_into_one_call_with_the_date():
    client = _client()
    Pipeline(client).process_meeting(TRANSCRIPT, now=datetime(2026, 7, 29, 14, 0))

    feature, user = client.calls[0]
    assert feature == "meeting_notes"
    assert TRANSCRIPT in user  # not chunked, not truncated
    assert "2026-07-29" in user


def test_a_long_transcript_gets_a_context_window_that_holds_it():
    """Ollama drops silently what does not fit — which is what the prompt forbids."""
    long_meeting = "wort " * 20000  # ~100k characters, an hour of talking
    client = _client()

    Pipeline(client).process_meeting(long_meeting)

    assert client.context["meeting_notes"] > 8192

    short = _client()
    Pipeline(short).process_meeting("kurz")
    assert short.context["meeting_notes"] == 8192  # no window bought for nothing


def test_the_result_is_a_draft_and_creates_nothing():
    summary = Pipeline(_client()).process_meeting(TRANSCRIPT)

    assert summary["meeting"]["title"] == "Sprint-Planung Q3"
    assert summary["meeting"]["text"].startswith("## Budget")
    assert "40k" in summary["meeting"]["text"]
    assert not summary.get("created")
    assert items_service.list_active() == []


def test_the_draft_is_streamed_while_it_is_written():
    """A condensed meeting takes a while — it has to be visibly written."""
    chunks: list[str] = []
    Pipeline(_client(), on_token=chunks.append).process_meeting(TRANSCRIPT)

    assert "".join(chunks) == PAGE


@pytest.mark.parametrize(
    "text, title, body_start",
    [
        ("# Titel\n\nInhalt", "Titel", "Inhalt"),
        ("Titel ohne Raute\n\nInhalt", "Titel ohne Raute", "Inhalt"),
        ("Ein ganzer Satz als erste Zeile.", "Meeting 29.07.2026", "Ein ganzer Satz"),
    ],
)
def test_the_title_is_taken_off_the_first_line(text, title, body_start):
    got_title, body = split_title(text, datetime(2026, 7, 29))
    assert got_title == title
    assert body.startswith(body_start)


# --- through the worker ----------------------------------------------------


def test_the_worker_routes_a_meeting_to_the_draft_pipeline():
    capture = capture_service.enqueue(TRANSCRIPT, CaptureMode.MEETING)

    assert worker.process_one(_client()) is True

    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.DONE
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
    assert message.summary_json["meeting"]["title"] == "Sprint-Planung Q3"
    assert items_service.list_active() == []  # a draft, not an entry


# --- accepting -------------------------------------------------------------


def _drafted() -> ChatMessage:
    capture = capture_service.enqueue(TRANSCRIPT, CaptureMode.MEETING)
    worker.process_one(_client())
    with session() as s:
        return s.query(ChatMessage).filter_by(capture_id=capture.id).one()


def test_accepting_writes_the_edited_text_to_the_wiki():
    message = _drafted()

    item = meeting_service.accept(message.id, "Sprint-Planung", "## Budget\n40k, korrigiert.")

    assert item.type is ItemType.NOTE
    assert item.title == "Sprint-Planung"
    assert "korrigiert" in item.notes
    notes = items_service.list_active(ItemType.NOTE)
    assert [n.id for n in notes] == [item.id]


def test_accepting_twice_updates_the_entry_instead_of_copying_it():
    message = _drafted()
    first = meeting_service.accept(message.id)

    second = meeting_service.accept(message.id, text="## Budget\nDoch 50k.")

    assert second.id == first.id
    assert "50k" in items_service.get(first.id).notes
    assert len(items_service.list_active(ItemType.NOTE)) == 1


def test_an_empty_draft_is_not_accepted():
    message = _drafted()

    assert meeting_service.accept(message.id, text="   ") is None
    assert items_service.list_active(ItemType.NOTE) == []


def test_an_edit_survives_without_being_accepted():
    message = _drafted()

    meeting_service.save_draft(message.id, text="halb getippt")

    assert meeting_service.draft(message.id)["text"] == "halb getippt"
    assert items_service.list_active(ItemType.NOTE) == []


# --- the recording ---------------------------------------------------------


def test_a_recorded_capture_keeps_its_audio(tmp_path):
    audio = tmp_path / "meeting.wav"
    audio.write_bytes(b"RIFF")

    capture = capture_service.enqueue(
        TRANSCRIPT, CaptureMode.MEETING, audio_path=str(audio), audio_seconds=93.5
    )

    stored = capture_service.get(capture.id)
    assert stored.audio_path == str(audio)
    assert stored.audio_seconds == pytest.approx(93.5)


def test_clearing_the_chat_takes_the_recording_with_it(tmp_path):
    audio = tmp_path / "meeting.wav"
    audio.write_bytes(b"RIFF")
    capture = capture_service.enqueue(TRANSCRIPT, CaptureMode.MEETING, audio_path=str(audio))
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.DONE

    capture_service.clear_history()

    assert not audio.exists()  # nothing left that could play it


def test_a_finished_recording_is_enqueued_as_a_meeting_with_its_audio(monkeypatch, tmp_path):
    numpy = pytest.importorskip("numpy")
    from mindunload import paths
    from mindunload.services import voice

    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING, keep_audio=True)
    monkeypatch.setattr(recorder, "_transcribe", lambda audio: " also das budget ")

    recorder._transcribe_and_enqueue([numpy.zeros((voice.SAMPLE_RATE * 2, 1), dtype="float32")])

    with session() as s:
        stored = s.query(Capture).one()
    assert stored.mode is CaptureMode.MEETING
    assert stored.raw_text == "also das budget"
    assert stored.audio_seconds == pytest.approx(2.0)
    assert wave.open(stored.audio_path, "rb").getnframes() == voice.SAMPLE_RATE * 2


def test_a_dictation_still_leaves_no_audio_behind(monkeypatch, tmp_path):
    """The mic button is unchanged: a spoken sentence is text, not a file."""
    numpy = pytest.importorskip("numpy")
    from mindunload import paths
    from mindunload.services import voice

    recordings = tmp_path / "recordings"
    recordings.mkdir()
    monkeypatch.setattr(paths, "recordings_dir", lambda: recordings)
    recorder = voice.VoiceCapture()
    monkeypatch.setattr(recorder, "_transcribe", lambda audio: "Notiz: X")

    recorder._transcribe_and_enqueue([numpy.zeros((voice.SAMPLE_RATE, 1), dtype="float32")])

    with session() as s:
        stored = s.query(Capture).one()
    assert stored.mode is CaptureMode.CAPTURE
    assert stored.audio_path is None
    assert list(recordings.iterdir()) == []


def test_the_recording_is_written_as_a_playable_wav(monkeypatch, tmp_path):
    numpy = pytest.importorskip("numpy")
    from mindunload import paths
    from mindunload.services import voice

    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    tone = numpy.zeros(voice.SAMPLE_RATE, dtype="float32")

    path = voice._write_wav(tone)

    with wave.open(path, "rb") as f:
        assert f.getnchannels() == 1
        assert f.getframerate() == voice.SAMPLE_RATE
        assert f.getnframes() == voice.SAMPLE_RATE  # one second, all of it
