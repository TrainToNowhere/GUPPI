"""The other side's voice out of the microphone track.

Over speakers the microphone records the other participants as well, and a
channel that holds both voices gets both written down — that is where "the last
words of one speaker show up under the other" came from. The fix is in the
signal, not in the text: the loopback copy is louder, so it can be subtracted
(mic - a * system) before whisper ever sees the channel. The text-level net
only catches what slipped through.
"""

from __future__ import annotations

import numpy as np
import pytest

from mindunload.services import voice
from mindunload.services.voice import SPEAKER_ME, SPEAKER_OTHERS

SAMPLE_RATE = voice.SAMPLE_RATE


def _noise(seconds: float, seed: int) -> np.ndarray:
    """A stand-in for speech: deterministic, so a test can repeat itself."""
    rng = np.random.default_rng(seed)
    return (rng.standard_normal(int(SAMPLE_RATE * seconds)) * 0.1).astype("float32")


def _correlation(one: np.ndarray, other: np.ndarray) -> float:
    return float(np.dot(one, other) / (np.linalg.norm(one) * np.linalg.norm(other) or 1))


class RecordingWhisper:
    """A whisper that keeps the audio it was handed and finds no words in it."""

    def __init__(self) -> None:
        self.audios: list[np.ndarray] = []

    def transcribe(self, audio, **kwargs):
        self.audios.append(np.asarray(audio))
        return iter(()), None


@pytest.fixture
def recorder(monkeypatch):
    model = RecordingWhisper()
    capture = voice.VoiceCapture()
    monkeypatch.setattr(capture, "_model", lambda: model)
    return capture, model


# --- the subtraction itself ------------------------------------------------


def test_the_echo_is_taken_out_of_the_microphone():
    others = _noise(6, seed=1)
    mine = _noise(6, seed=2)
    mic = mine + 0.4 * others  # speakers: my voice plus 40 % of theirs

    cleaned, gain = voice.without_echo(mic, others)

    assert gain == pytest.approx(0.4, abs=0.01)
    # what is left is the user's voice, not the other side's
    assert _correlation(cleaned, mine) > 0.99
    assert abs(_correlation(cleaned, others)) < 0.01


def test_with_headphones_nothing_is_subtracted():
    """No echo means a gain of ~0, and the track has to stay untouched."""
    mic = _noise(6, seed=3)

    cleaned, gain = voice.without_echo(mic, _noise(6, seed=4))

    assert cleaned is mic
    assert abs(gain) < 0.05


def test_a_doubled_channel_is_not_mistaken_for_an_echo():
    """A loopback delivering the microphone's own signal would come out at ~1:
    subtracting it would silence the user instead of the echo."""
    others = _noise(6, seed=5)
    mic = others * 0.99

    cleaned, gain = voice.without_echo(mic, others)

    assert cleaned is mic
    assert gain > voice.ECHO_GAIN_CEILING


def test_a_subtraction_that_would_swallow_the_microphone_is_skipped():
    others = _noise(6, seed=6)
    mic = 0.85 * others + 0.001 * _noise(6, seed=7)

    cleaned, gain = voice.without_echo(mic, others)

    assert cleaned is mic  # not a big cleanup, a muted channel


def test_a_silent_system_track_cannot_be_subtracted():
    mic = _noise(2, seed=8)

    cleaned, gain = voice.without_echo(mic, np.zeros_like(mic))

    assert cleaned is mic
    assert gain == 0.0


# --- and where it is applied ----------------------------------------------


def test_only_the_microphone_is_cleaned():
    """A loopback is a digital tap of what the machine plays — it cannot hear
    the room, so its track is left exactly as recorded."""
    others = _noise(4, seed=9)
    mic = _noise(4, seed=10) + 0.3 * others

    cleaned = voice._debleed([(SPEAKER_ME, mic), (SPEAKER_OTHERS, others)])

    by_speaker = dict(cleaned)
    assert by_speaker[SPEAKER_OTHERS] is others
    assert by_speaker[SPEAKER_ME] is not mic
    assert abs(_correlation(by_speaker[SPEAKER_ME], others)) < 0.01


def test_a_dictation_has_nothing_to_clean():
    sources = [(SPEAKER_ME, _noise(3, seed=11))]

    assert voice._debleed(sources) is sources


def test_a_meeting_that_only_heard_the_loopback_is_left_alone():
    sources = [(SPEAKER_OTHERS, _noise(3, seed=12))]

    assert voice._debleed(sources) is sources


def test_whisper_is_handed_the_cleaned_channel(recorder):
    """The whole point: the echo is gone before it can be written down twice."""
    others = _noise(4, seed=13)
    mic = _noise(4, seed=14) + 0.5 * others
    capture, model = recorder

    capture._transcribe_live(
        1, [(SPEAKER_ME, mic), (SPEAKER_OTHERS, others)], 4.0
    )

    heard = model.audios[0]  # the microphone channel, as whisper received it
    assert abs(_correlation(heard, others)) < 0.01
    assert _correlation(heard, mic) < 0.95  # something *was* removed


# --- the net for what slipped through -------------------------------------


def test_a_leftover_echo_beside_the_turn_it_echoes_is_dropped():
    """Whisper's segment boundaries wobble by up to a second; a duplicated
    sentence that starts just after the original is still a duplicate."""
    turns = [
        (10.0, 12.0, SPEAKER_OTHERS, "Das Angebot ist kalkuliert"),
        (12.4, 13.6, SPEAKER_ME, "Das Angebot ist kalkuliert"),
    ]

    assert voice._drop_echoes(turns) == [turns[0]]


def test_a_real_reply_further_away_is_kept():
    turns = [
        (10.0, 12.0, SPEAKER_OTHERS, "Das Angebot ist kalkuliert"),
        (14.0, 15.0, SPEAKER_ME, "Das Angebot ist kalkuliert"),
    ]

    assert voice._drop_echoes(turns) == turns
