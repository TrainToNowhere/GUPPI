"""A notification is silent or chimes (#1729: reading aloud is gone)."""

from __future__ import annotations

import pytest

from guppi.services import announce


def test_default_is_silent():
    assert announce.mode() == announce.OFF


def test_the_chime_can_be_switched_on():
    announce.set_mode(announce.CHIME)
    assert announce.mode() == announce.CHIME


def test_a_stored_speech_setting_from_before_is_silence():
    """#1729: "speech" was a mode until 2026-12-09; whoever had it now hears nothing rather than an error."""
    from guppi.services import settings

    settings.set(announce.SETTING_KEY, "speech")
    assert announce.mode() == announce.OFF
    announce.set_mode("speech")
    assert announce.mode() == announce.OFF


def test_unknown_stored_value_is_treated_as_off():
    announce.set_mode("trumpet")
    assert announce.mode() == announce.OFF


def test_announce_off_does_nothing(monkeypatch):
    calls = []
    monkeypatch.setattr(announce, "_chime", lambda *a: calls.append(a))
    announce.set_mode(announce.OFF)
    announce.announce("Aufgabe fällig", "Backup ausführen")
    assert calls == []


def test_a_failing_output_never_escapes(caplog):
    def boom(title, body):
        raise RuntimeError("no audio device")

    announce._guard(boom, "Aufgabe fällig", "")  # would fail the test if it raised


def test_chime_is_a_bell_struck_twice_over_two_seconds():
    numpy = __import__("numpy")
    samples = announce.chime_samples()

    assert len(samples) == int(announce.SAMPLE_RATE * announce.CHIME_SECONDS)
    assert numpy.abs(samples).max() <= announce.CHIME_VOLUME + 1e-6

    def loudness(second: float) -> float:
        start = int(announce.SAMPLE_RATE * second)
        return float(numpy.abs(samples[start : start + announce.SAMPLE_RATE // 50]).max())

    second_strike = announce.CHIME_STRIKES[1]
    # Each strike is an attack that dies away, and the second one rises again
    # out of the first one's tail — that is what makes it two rings, not one.
    assert loudness(0.0) > loudness(second_strike - 0.05)
    assert loudness(second_strike) > loudness(second_strike - 0.05)
    assert loudness(1.9) < 0.05 * announce.CHIME_VOLUME  # rung out by the end
    assert abs(float(samples[0])) < 1e-3 and abs(float(samples[-1])) < 1e-3  # no clicks


def test_two_sounds_at_once_play_one_after_the_other(monkeypatch):
    """`sounddevice.play` keeps one global stream: a second call stops and closes
    the first one's while it plays. Lived in: two reminders due at the same
    minute chimed from two threads, and PortAudio aborted the whole app
    (crash.log 2026-12-02 10:25, three threads inside `sd.play`)."""
    import sys
    import threading
    import time
    import types

    playing, overlaps = [], []

    def play(samples, rate, blocking=False):
        if playing:
            overlaps.append(1)
        playing.append(1)
        time.sleep(0.05)
        playing.pop()

    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(play=play))
    threads = [threading.Thread(target=announce._chime, args=("Termin", "")) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert overlaps == []
