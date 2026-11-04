"""Who said what, from the two channels a meeting records.

The microphone is the user, the loopback is everyone else on the call — that is
why the attribution needs no diarization model. It needs the two tracks
transcribed separately and merged back into one timeline. What the tests pin
down: the merged turns keep the order they were said in, consecutive segments
of one voice become one paragraph, a dictation keeps its unlabelled text, and
the microphone's copy of the system sound (speakers instead of headphones) does
not land in the transcript twice.
"""

from __future__ import annotations

import numpy as np
import pytest

from mindunload.i18n import t
from mindunload.services import voice
from mindunload.services.voice import SPEAKER_ME, SPEAKER_OTHERS, VoiceCapture

MIC = 0.1  # the level that marks the microphone track
OTHERS = 0.2  # ... and the one that marks the system sound


class FakeWord:
    def __init__(self, start: float) -> None:
        self.start = start


class FakeSegment:
    def __init__(self, start: float, end: float, text: str, first_word: float | None = None) -> None:
        self.start, self.end, self.text = start, end, text
        # Whisper starts a segment at the top of the silence before the words.
        self.words = [FakeWord(start if first_word is None else first_word)]


class FakeWhisper:
    """A whisper that says what the test queued, per track.

    The tracks are told apart by their first sample: 0.1 is the microphone,
    0.2 the system sound. That way a test states what each side said and the
    code under test does the mixing.
    """

    def __init__(self, mic=(), others=()) -> None:
        self.by_level = {MIC: list(mic), OTHERS: list(others)}
        self.options: list[dict] = []

    def transcribe(self, audio, **kwargs):
        self.options.append(kwargs)
        level = round(float(audio[0]), 1)
        return [FakeSegment(*parts) for parts in self.by_level[level]], None


@pytest.fixture
def recorder(monkeypatch):
    """A VoiceCapture whose model is a FakeWhisper."""

    def make(mic=(), others=()):
        model = FakeWhisper(mic, others)
        capture = VoiceCapture(mode=voice.CaptureMode.MEETING)
        monkeypatch.setattr(capture, "_model", lambda: model)
        return capture, model

    return make


def _track(level: float, length: int = 16000):
    return np.full(length, level, dtype="float32")


# --- the channels ----------------------------------------------------------


def test_the_microphone_is_me_and_the_loopback_is_everyone_else():
    sources = voice._sources([_track(MIC).reshape(-1, 1)], [_track(OTHERS).reshape(-1, 1)])

    assert [speaker for speaker, _ in sources] == [SPEAKER_ME, SPEAKER_OTHERS]


def test_a_source_that_recorded_nothing_drops_out():
    """A loopback device that never delivered a frame costs the labels, not the
    dictation — a single track must not come with an empty one beside it."""
    sources = voice._sources([_track(MIC).reshape(-1, 1)], [])

    assert [speaker for speaker, _ in sources] == [SPEAKER_ME]


def test_the_tracks_are_padded_to_the_same_length():
    sources = voice._sources(
        [_track(MIC, 4).reshape(-1, 1)], [_track(OTHERS, 2).reshape(-1, 1)]
    )

    aligned = voice._aligned(sources)

    assert [len(track) for _, track in aligned] == [4, 4]
    assert list(aligned[1][1]) == [OTHERS, OTHERS, 0.0, 0.0]


# --- the transcript --------------------------------------------------------


def test_a_dictation_gets_no_speaker_labels(recorder):
    """One channel, one speaker: "Ich:" in front of every sentence would be
    noise rather than information."""
    capture, _ = recorder(mic=[(0.0, 1.0, "Kickoff Donnerstag")])

    text = capture._transcribe_live(1, [(SPEAKER_ME, _track(MIC))], 1.0)

    assert text == "Kickoff Donnerstag"


def test_the_turns_come_back_in_the_order_they_were_said(recorder):
    capture, _ = recorder(
        mic=[(5.0, 6.0, "vorher das Angebot kalkulieren")],
        others=[(0.0, 4.0, "Wollen wir den Kickoff am Donnerstag machen?")],
    )

    text = capture._transcribe_live(
        1, [(SPEAKER_ME, _track(MIC)), (SPEAKER_OTHERS, _track(OTHERS))], 1.0
    )

    assert text.splitlines() == [
        f"{t('meeting.speaker.others')}: Wollen wir den Kickoff am Donnerstag machen?",
        f"{t('meeting.speaker.me')}: vorher das Angebot kalkulieren",
    ]


def test_one_voice_stays_one_paragraph(recorder):
    """Whisper cuts a monologue into segments of a few words; twenty lines with
    the same label in front of them read like twenty interruptions."""
    capture, _ = recorder(
        mic=[],
        others=[
            (0.0, 2.0, "Also der Kickoff."),
            (2.0, 4.0, "Donnerstag um drei."),
            (4.0, 6.0, "Und vorher das Angebot."),
        ],
    )

    text = capture._transcribe_live(1, [(SPEAKER_OTHERS, _track(OTHERS))], 1.0)

    assert text.splitlines() == [
        f"{t('meeting.speaker.others')}: Also der Kickoff. Donnerstag um drei. Und vorher das Angebot."
    ]


def test_the_speaker_changes_the_paragraph(recorder):
    capture, _ = recorder(
        mic=[(2.0, 3.0, "Machen wir.")],
        others=[(0.0, 2.0, "Kickoff am Donnerstag?"), (3.0, 4.0, "Gut.")],
    )

    text = capture._transcribe_live(
        1, [(SPEAKER_ME, _track(MIC)), (SPEAKER_OTHERS, _track(OTHERS))], 1.0
    )

    assert text.splitlines() == [
        f"{t('meeting.speaker.others')}: Kickoff am Donnerstag?",
        f"{t('meeting.speaker.me')}: Machen wir.",
        f"{t('meeting.speaker.others')}: Gut.",
    ]


# --- hearing yourself through the speakers ---------------------------------


def test_the_microphone_s_copy_of_the_system_sound_is_dropped():
    """Speakers instead of headphones: the mic hears the other side too, and
    without this the transcript says everything twice."""
    turns = [
        (0.0, 3.0, SPEAKER_OTHERS, "Wollen wir den Kickoff am Donnerstag machen"),
        (0.2, 3.0, SPEAKER_ME, "wollen wir den kickoff am donnerstag machen"),
    ]

    assert voice._drop_echoes(turns) == [turns[0]]


def test_talking_over_someone_is_not_an_echo():
    """The user's own words are in the transcript nowhere else — dropping them
    would lose the half of the meeting that was not written down."""
    turns = [
        (0.0, 3.0, SPEAKER_OTHERS, "Wollen wir den Kickoff am Donnerstag machen"),
        (0.5, 3.0, SPEAKER_ME, "Moment, das Angebot fehlt noch"),
    ]

    assert voice._drop_echoes(turns) == turns


def test_the_same_words_at_a_different_time_are_not_an_echo():
    turns = [
        (0.0, 3.0, SPEAKER_OTHERS, "Guten Morgen"),
        (10.0, 12.0, SPEAKER_ME, "Guten Morgen"),
    ]

    assert voice._drop_echoes(turns) == turns


# --- what whisper is asked ------------------------------------------------


def test_the_previous_window_is_not_carried_into_the_next(recorder):
    """`condition_on_previous_text` is what makes a long meeting repeat a
    sentence for minutes once it drifts onto a topic it has already heard."""
    capture, model = recorder(mic=[(0.0, 1.0, "Notiz")])

    capture._transcribe_live(1, [(SPEAKER_ME, _track(MIC))], 1.0)

    assert model.options[0]["condition_on_previous_text"] is False
    assert model.options[0]["vad_filter"] is True
    assert model.options[0]["word_timestamps"] is True


def test_a_turn_is_ordered_by_its_first_word_not_by_its_segment_start(recorder):
    """Whisper gives a segment the start of the silence before it, so a sentence
    spoken a second in can claim second zero and jump ahead of what was said
    before it."""
    capture, _ = recorder(
        mic=[(0.0, 4.0, "Ja, aber vorher das Angebot", 0.9)],
        others=[(0.0, 2.2, "Kickoff am Donnerstag?", 0.0)],
    )

    text = capture._transcribe_live(
        1, [(SPEAKER_ME, _track(MIC)), (SPEAKER_OTHERS, _track(OTHERS))], 1.0
    )

    assert text.splitlines()[0].startswith(t("meeting.speaker.others"))


def test_a_dictation_costs_one_pass(recorder):
    """A dictation must not pay for a second pass over a channel it never had."""
    capture, model = recorder(mic=[(0.0, 1.0, "Notiz")])

    capture._transcribe_live(1, [(SPEAKER_ME, _track(MIC))], 1.0)

    assert len(model.options) == 1


def test_two_channels_cost_two_passes(recorder):
    """Twice the work of one pass over the mix — the price of knowing who spoke."""
    capture, model = recorder(mic=[(0.0, 1.0, "Ja")], others=[(0.0, 1.0, "Nein")])

    capture._transcribe_live(1, [(SPEAKER_ME, _track(MIC)), (SPEAKER_OTHERS, _track(OTHERS))], 1.0)

    assert len(model.options) == 2


def test_the_transcript_is_published_while_it_grows(recorder):
    """The chat polls the live buffer: a meeting must be watchable, not a
    frozen "transcribing…" until the last word."""
    from mindunload.services import stream

    capture, _ = recorder(
        mic=[(0.0, 1.0, "Ja")], others=[(0.0, 1.0, "Wollen wir?"), (1.0, 2.0, "Donnerstag?")]
    )
    published: list[str] = []
    original = stream.publish

    def spy(capture_id: int, text: str) -> None:
        published.append(text)
        original(capture_id, text)

    recorder_module = __import__("mindunload.services.voice", fromlist=["stream"])
    recorder_module.stream.publish = spy
    try:
        capture._transcribe_live(1, [(SPEAKER_OTHERS, _track(OTHERS))], 2.0)
    finally:
        recorder_module.stream.publish = original

    assert published[0] == f"{t('meeting.speaker.others')}: Wollen wir?"
    assert published[-1] == f"{t('meeting.speaker.others')}: Wollen wir? Donnerstag?"


def test_the_progress_counts_across_the_two_channels(recorder):
    """The second pass is not a step backwards: the bar is the whole job."""
    capture, _ = recorder(mic=[(0.0, 1.0, "Ja")], others=[(0.0, 1.0, "Nein")])
    seen: list[float] = []
    original = voice._set_progress

    voice._set_progress = lambda capture_id, value: seen.append(value) or original(capture_id, value)
    try:
        capture._transcribe_live(1, [(SPEAKER_ME, _track(MIC)), (SPEAKER_OTHERS, _track(OTHERS))], 1.0)
    finally:
        voice._set_progress = original

    assert seen == sorted(seen)  # never going backwards
    assert seen[-1] == 1.0


def test_the_recording_keeps_both_sides():
    """The WAV is what the meeting sounded like, so it stays the mix even
    though the text is transcribed per channel."""
    mixed = voice._mix([_track(MIC).reshape(-1, 1)], [_track(OTHERS).reshape(-1, 1)])

    assert np.allclose(mixed, np.full(16000, MIC + OTHERS, dtype="float32"))
