"""Whisper gets the user's own words as a hint (journal E58).

Measured with the app's model on spoken test sentences: names and loanwords
("Flyer" → "Flühe", "Müller" → "Miller", "Teammeeting" → "Tiermetting") went
from 33 % to 8 % word errors with the words of the user's entries as hotwords;
sentences about other things stayed at 17 %.
"""

from __future__ import annotations

from types import SimpleNamespace

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import voice


def test_the_vocabulary_holds_the_words_of_open_entries_and_their_tags():
    items_service.create(ItemType.TASK, "Druckfreigabe Flyer A5", tags=["druck", "flyer"])
    items_service.create(ItemType.TASK, "Teammeeting mit Mehmet")
    done = items_service.create(ItemType.TASK, "Steuererklärung Abgabe")
    items_service.set_done(done.id, True)

    words = voice.vocabulary().split(", ")

    assert {"Druckfreigabe", "Flyer", "Teammeeting", "Mehmet"} <= set(words)
    assert "Steuererklärung" not in words  # done: no longer what the user talks about
    assert "mit" not in words  # too short to be a hint


def test_the_vocabulary_is_short_and_has_each_word_once():
    for index in range(300):
        items_service.create(ItemType.TASK, f"Kundenprojekt Nummer{index} Abstimmung")

    hint = voice.vocabulary()

    assert len(hint) <= voice.VOCABULARY_MAX_CHARS
    words = [word.casefold() for word in hint.split(", ")]
    assert len(words) == len(set(words))


def test_an_empty_database_gives_no_hint():
    assert voice.vocabulary() == ""


class _RecordingModel:
    def __init__(self):
        self.options = {}

    def transcribe(self, audio, **kwargs):
        self.options = kwargs
        return [SimpleNamespace(text=" Flyer für Müller ", start=0.0, end=1.0, words=[])], SimpleNamespace(duration=1.0)


def test_the_browser_microphone_passes_the_vocabulary_and_skips_word_times(monkeypatch):
    """Word times order two speakers in a meeting; a file from the browser is
    joined into one text, so they only cost time (~13 %, E58)."""
    items_service.create(ItemType.TASK, "Rechnung Müller schreiben")
    model = _RecordingModel()
    monkeypatch.setattr(voice.VoiceCapture, "_model", lambda self: model)

    text, seconds = voice.transcribe_file("/tmp/does-not-matter.webm")

    assert text == "Flyer für Müller"
    assert "Müller" in model.options["hotwords"]
    assert model.options["word_timestamps"] is False


def test_no_entries_means_no_hotwords_argument_value(monkeypatch):
    model = _RecordingModel()
    monkeypatch.setattr(voice.VoiceCapture, "_model", lambda self: model)

    voice.transcribe_file("/tmp/does-not-matter.webm")

    assert model.options["hotwords"] is None


def test_a_transcription_leaves_a_line_in_the_log(monkeypatch, caplog):
    """The log said nothing about dictation at all — not the time it took, not a
    failure (star map, 2026-11-24). Counts only, never the words."""
    import logging

    caplog.set_level(logging.INFO, logger="guppi.services.voice")
    monkeypatch.setattr(voice.VoiceCapture, "_model", lambda self: _RecordingModel())

    voice.transcribe_file("/tmp/does-not-matter.webm")

    assert "transcribed 1.0 s of audio" in caplog.text
    assert "Flyer" not in caplog.text


def test_a_database_error_gives_no_hint_rather_than_no_transcript(monkeypatch):
    """Review of 2026-11-24: the hint is optional — a locked database must not
    make the dictation fail."""
    import guppi.db.engine as engine

    def broken():
        raise RuntimeError("database is locked")

    monkeypatch.setattr(engine, "session", broken)

    assert voice.vocabulary() == ""


def test_words_with_digits_are_no_hint():
    """Ticket keys ("WEB-101"), sizes ("A5") and years help whisper nothing and
    would crowd out the words it mishears."""
    items_service.create(ItemType.TASK, "WEB-101 Checkout Flyer A5 2025")

    words = voice.vocabulary().split(", ")

    assert "Checkout" in words and "Flyer" in words
    assert not any(any(ch.isdigit() for ch in word) for word in words)
