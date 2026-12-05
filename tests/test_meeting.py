"""Recorded meetings: transcript in, wiki page out, saved by the worker.

The rules the feature stands on: the whole transcript goes to the model in one
call, the worker writes the resulting page as a note, and the first chat view
opens that note once and offers undo once. The recording itself is kept, so a
bubble can play back what was actually said. The explicit `accept()` path stays
available to the service tests for filing rules.
"""

from __future__ import annotations

import wave
from datetime import datetime

import pytest
from conftest import FakeLlmClient

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, ItemType
from guppi import meeting_page
from guppi.llm import prompts
from guppi.meeting_page import split_title
from guppi.pipeline import Pipeline
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import meeting as meeting_service

PAGE = """# Sprint-Planung Q3

## Budget
Das Budget bleibt bei 40k.

## Aufgaben
- Anna: Angebot bis Freitag
"""

TRANSCRIPT = "also guten morgen erstmal wie war euer wochenende ähm also das budget bleibt bei 40k"


def _client(page: str = PAGE, meta: dict | None = None) -> FakeLlmClient:
    """The two calls a meeting makes: the page, then what it is filed under."""
    from guppi.llm.schemas import MeetingMeta

    return FakeLlmClient(
        {
            "meeting_notes": [page],
            "meeting_meta": [
                MeetingMeta(**(meta or {"category": "Projekt Polaris", "tags": ["budget"]}))
            ],
        }
    )


def _chunked_client(parts: int | None):
    """The calls a meeting makes when it is summarized in parts.

    `parts=None` means "as many as the transcript needs", which is what a test
    of the splitting itself wants.
    """
    from guppi.llm.schemas import MeetingMeta

    counter = {"n": 0}

    class Chunked(FakeLlmClient):
        def generate(self, feature, system, user, model, think=False, on_token=None):
            if feature == "meeting_part":
                counter["n"] += 1
                if on_token is not None:
                    on_token("")
                self.calls.append((feature, user))
                return f"Notiz zu Teil {counter['n']}"
            if feature == "meeting_merge":
                self.calls.append((feature, user))
                if on_token is not None:
                    on_token("# Zusammengeführtes Meeting\n\n## Budget\n40k")
                return "# Zusammengeführtes Meeting\n\n## Budget\n40k"
            return super().generate(feature, system, user, model, think=think, on_token=on_token)

    return Chunked(
        {
            "meeting_meta": [MeetingMeta(category="Polaris", tags=["budget"])],
        }
    )


# --- the summarizing call --------------------------------------------------


def test_the_whole_transcript_goes_into_one_call_with_the_date():
    client = _client()
    Pipeline(client).process_meeting(TRANSCRIPT, now=datetime(2026, 7, 29, 14, 0))

    feature, user = client.calls[0]
    assert feature == "meeting_notes"
    assert TRANSCRIPT in user  # not chunked, not truncated
    assert "2026-07-29" in user


def test_an_hour_of_talking_is_still_one_call():
    long_meeting = "wort " * 12000  # ~60k characters
    client = _client()

    Pipeline(client).process_meeting(long_meeting)

    assert [call[0] for call in client.calls] == ["meeting_notes", "meeting_meta"]


def test_a_transcript_too_long_for_a_window_is_summarized_in_parts(monkeypatch):
    """An hour of talking plus a screen reading every minute is several hundred
    thousand characters — more than any window this app will ask for. Then the
    meeting is condensed part by part and the parts are merged."""
    monkeypatch.setattr(meeting_page, "CHUNK_CHARS", 70_000)  # 200k characters → 3 parts
    client = _chunked_client(parts=3)

    Pipeline(client).process_meeting("wort " * 40000)  # ~200k characters

    features = [call[0] for call in client.calls]
    assert features == ["meeting_part"] * 3 + ["meeting_merge", "meeting_meta"]


def test_a_server_with_a_smaller_window_gets_the_meeting_in_parts(monkeypatch):
    """The 47-minute meeting of 2026-11-27 (~40k characters) fits the app's 32768 but not the
    16384 that qwen3-coder-30b was served with: one call would be refused or cut off."""
    from guppi.llm import colibri

    monkeypatch.setattr(colibri, "served_context", lambda: 16384)
    client = _chunked_client(parts=None)

    Pipeline(client).process_meeting("wort " * 8000)  # 40k characters

    features = [call[0] for call in client.calls]
    assert features[0] == "meeting_part" and "meeting_merge" in features


def test_a_larger_server_window_does_not_widen_the_app_s_line(monkeypatch):
    from guppi.llm import colibri

    monkeypatch.setattr(colibri, "served_context", lambda: 262144)

    assert meeting_page.meeting_window() == meeting_page.MAX_NUM_CTX


def test_the_prompt_counts_toward_the_window():
    """meeting_notes.txt is ~3100 characters: a transcript that alone just fits must not fill the window."""
    window = 16384
    just_fits_alone = "w" * ((window - meeting_page.MEETING_ANSWER_TOKENS) * meeting_page.CHARS_PER_TOKEN)

    assert not meeting_page.fits_one_window(just_fits_alone, window)


def test_a_page_cut_at_the_window_is_written_in_parts_instead(monkeypatch):
    from guppi.llm.openrouter import AnswerCut

    client = _chunked_client(parts=None)
    original = client.generate

    def generate(feature, system, user, model, think=False, on_token=None):
        if feature == "meeting_notes":
            raise AnswerCut("cut off")
        return original(feature, system, user, model, think=think, on_token=on_token)

    client.generate = generate

    Pipeline(client).process_meeting(TRANSCRIPT)

    assert [call[0] for call in client.calls][:2] == ["meeting_part", "meeting_merge"]


def test_an_implausible_server_window_is_ignored(monkeypatch):
    from guppi.llm import colibri

    for bogus in (-1, 0, 512):
        monkeypatch.setattr(colibri, "served_context", lambda bogus=bogus: bogus)
        assert meeting_page.meeting_window() == meeting_page.MAX_NUM_CTX


def test_no_part_of_the_transcript_is_left_out():
    """The whole point of the long path: every character of the transcript goes
    into exactly one part call."""
    transcript = "".join(f"Ich: Satz Nummer {index}.\n" for index in range(6000))
    client = _chunked_client(parts=None)

    Pipeline(client).process_meeting(transcript)

    parts = [user for feature, user in client.calls if feature == "meeting_part"]
    assert len(parts) > 1
    joined = "".join(part.split("of the transcript:\n\n", 1)[1] for part in parts)
    assert joined == transcript


def test_the_merge_sees_the_notes_of_every_part(monkeypatch):
    monkeypatch.setattr(meeting_page, "CHUNK_CHARS", 45_000)
    client = _chunked_client(parts=4)

    Pipeline(client).process_meeting("wort " * 40000)

    merge_user = next(user for feature, user in client.calls if feature == "meeting_merge")
    for index in range(1, 5):
        assert f"### Part {index}" in merge_user
        assert f"Notiz zu Teil {index}" in merge_user


def test_the_merged_page_is_what_the_draft_carries(monkeypatch):
    monkeypatch.setattr(meeting_page, "CHUNK_CHARS", 100_000)
    client = _chunked_client(parts=2)

    summary = Pipeline(client).process_meeting("wort " * 40000)

    assert summary["meeting"]["title"] == "Zusammengeführtes Meeting"
    assert "## Budget" in summary["meeting"]["text"]


def test_the_meeting_prompt_keeps_its_format_rules_for_the_merge():
    """One file of format rules, so the two paths cannot drift apart."""
    assert "The message does NOT contain a transcript this time" in meeting_page.MERGE_RULE
    assert "No preamble, no closing remark" in prompts.load(
        "meeting_notes", with_language_rule=False
    )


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


def test_the_worker_saves_the_meeting_page_and_marks_the_first_view():
    capture = capture_service.enqueue(TRANSCRIPT, CaptureMode.MEETING)

    assert worker.process_one(_client()) is True

    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.DONE
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        summary = dict(message.summary_json)
        message_id = message.id
    assert summary["meeting"]["title"] == "Sprint-Planung Q3"
    notes = items_service.list_active(ItemType.NOTE)
    assert [note.title for note in notes] == ["Sprint-Planung Q3"]
    assert summary["meeting_auto_saved"] is True
    assert summary["accepted_item_id"] == notes[0].id
    assert meeting_service.claim_editor_jump(message_id) == notes[0].id
    assert meeting_service.claim_editor_jump(message_id) is None  # only the first view


def test_undo_removes_an_automatically_saved_meeting_page():
    capture = capture_service.enqueue(TRANSCRIPT, CaptureMode.MEETING)
    assert worker.process_one(_client()) is True
    with session() as s:
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        message_id = message.id
        item_id = message.summary_json["accepted_item_id"]

    assert capture_service.undo(message_id) is True

    assert items_service.get(item_id) is None
    with session() as s:
        summary = dict(s.get(ChatMessage, message_id).summary_json)
    assert summary["undone"] is True
    assert "accepted_item_id" not in summary


# --- accepting -------------------------------------------------------------


def _drafted() -> ChatMessage:
    """A stored page without the worker's automatic save.

    The service still supports an explicit `accept()`; the tests below exercise
    that path directly so the filing rules stay covered independently of the
    worker.
    """
    capture = capture_service.enqueue(TRANSCRIPT, CaptureMode.MEETING)
    summary = {
        "meeting": {
            "title": "Sprint-Planung Q3",
            "text": "## Budget\nDas Budget bleibt bei 40k.",
            "category": "Projekt Polaris",
            "tags": ["budget"],
        }
    }
    with session() as s:
        message = ChatMessage(capture_id=capture.id, summary_json=summary)
        s.add(message)
        s.flush()
        return message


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
    from guppi import paths
    from guppi.services import voice

    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING, keep_audio=True)
    monkeypatch.setattr(
        recorder, "_transcribe_live", lambda capture_id, sources, seconds: " also das budget "
    )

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
    from guppi import paths
    from guppi.services import voice

    recordings = tmp_path / "recordings"
    recordings.mkdir()
    monkeypatch.setattr(paths, "recordings_dir", lambda: recordings)
    recorder = voice.VoiceCapture()
    monkeypatch.setattr(
        recorder, "_transcribe_live", lambda capture_id, sources, seconds: "Notiz: X"
    )

    recorder._transcribe_and_enqueue([numpy.zeros((voice.SAMPLE_RATE, 1), dtype="float32")])

    with session() as s:
        stored = s.query(Capture).one()
    assert stored.mode is CaptureMode.CAPTURE
    assert stored.audio_path is None
    assert stored.audio_seconds == pytest.approx(1.0)  # the bubble still says it was spoken
    assert list(recordings.iterdir()) == []


def test_the_recording_is_written_as_a_playable_wav(monkeypatch, tmp_path):
    numpy = pytest.importorskip("numpy")
    from guppi import paths
    from guppi.services import voice

    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    tone = numpy.zeros(voice.SAMPLE_RATE, dtype="float32")

    path = voice._write_wav(tone)

    with wave.open(path, "rb") as f:
        assert f.getnchannels() == 1
        assert f.getframerate() == voice.SAMPLE_RATE
        assert f.getnframes() == voice.SAMPLE_RATE  # one second, all of it


def test_a_recorder_told_not_to_watch_the_screen_starts_no_watcher(monkeypatch):
    """The browser takes the meeting's pictures; the native recorder only listens (spec 2026-11-27)."""
    from guppi.services import screens, voice

    monkeypatch.setattr(screens, "auto_interval", lambda: 60.0)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING, screen_watch=False)
    monkeypatch.setattr(recorder, "_require_audio_deps", lambda: None)
    monkeypatch.setattr(recorder, "_begin", lambda: None)

    recorder.begin_recording()

    assert recorder._screen_watch is None


def test_text_handed_over_at_the_stop_follows_the_transcript(monkeypatch, tmp_path):
    """The browser's screen notes join the native transcript as they join the browser's."""
    numpy = pytest.importorskip("numpy")
    from guppi import paths
    from guppi.services import voice

    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING, keep_audio=True)
    monkeypatch.setattr(recorder, "_transcribe_live", lambda capture_id, sources, seconds: "also das budget")

    recorder._transcribe_and_enqueue(
        [numpy.zeros((voice.SAMPLE_RATE * 2, 1), dtype="float32")], extra_text="  Folie: Budget 2027 "
    )

    with session() as s:
        stored = s.query(Capture).one()
    assert stored.raw_text == "also das budget\n\nFolie: Budget 2027"


def test_a_meeting_with_no_speech_stays_in_the_chat_as_failed(monkeypatch, tmp_path):
    """Review finding 7: the page said "transcribing", so something has to follow."""
    numpy = pytest.importorskip("numpy")
    from guppi import paths
    from guppi.services import voice

    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING, keep_audio=True)
    monkeypatch.setattr(recorder, "_transcribe_live", lambda capture_id, sources, seconds: "  ")

    recorder._transcribe_and_enqueue([numpy.zeros((voice.SAMPLE_RATE * 2, 1), dtype="float32")])

    with session() as s:
        stored = s.query(Capture).one()
    assert stored.status is CaptureStatus.FAILED
    assert stored.audio_path  # the recording still plays
    assert recorder.saved.is_set()
