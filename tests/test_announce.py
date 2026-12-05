"""The two announcement channels are one setting, and speech is not endless."""

from __future__ import annotations

import pytest

from guppi.services import announce


def test_default_is_silent():
    assert announce.mode() == announce.OFF


def test_only_one_channel_can_be_on():
    announce.set_mode(announce.SPEECH)
    assert announce.mode() == announce.SPEECH

    announce.set_mode(announce.CHIME)
    assert announce.mode() == announce.CHIME  # speech went off with it


def test_unknown_stored_value_is_treated_as_off():
    announce.set_mode("trumpet")
    assert announce.mode() == announce.OFF


def test_spoken_text_is_plain_and_bounded():
    text = announce.spoken_text("**Termin**", "# 15:00: Kickoff `Stadtwerke`")
    assert "*" not in text and "#" not in text and "`" not in text
    assert text.startswith("Termin. 15:00: Kickoff")

    long = announce.spoken_text("Termin", "wort " * 400)
    assert len(long) <= announce.MAX_SPOKEN_CHARS + 2  # room for the ellipsis
    assert long.endswith("…")


def test_announce_off_does_nothing(monkeypatch):
    calls = []
    monkeypatch.setattr(announce, "_speak", lambda *a: calls.append(a))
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


def test_piper_voice_is_picked_by_language(monkeypatch, tmp_path):
    voices = tmp_path / "piper"
    voices.mkdir()
    (voices / "en_US-lessac-medium.onnx").touch()
    (voices / "de_DE-thorsten-medium.onnx").touch()
    monkeypatch.setattr("guppi.paths.data_dir", lambda: tmp_path)

    assert announce.piper_model_path("de").name == "de_DE-thorsten-medium.onnx"
    assert announce.piper_model_path("en").name == "en_US-lessac-medium.onnx"
    # A single voice is meant, whatever it is called.
    (voices / "de_DE-thorsten-medium.onnx").unlink()
    assert announce.piper_model_path("de").name == "en_US-lessac-medium.onnx"


def test_no_piper_voice_installed_is_not_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr("guppi.paths.data_dir", lambda: tmp_path)
    assert announce.piper_model_path("de") is None
    assert announce._speak_with_piper("Aufgabe fällig", "de") is False


def test_speech_prefers_the_neural_voice(monkeypatch):
    """Piper first; the robotic system voice only when there is no model."""
    monkeypatch.setattr(announce, "_speak_with_piper", lambda text, lang: True)
    monkeypatch.setattr(
        announce, "system_speech_command", lambda text, lang: pytest.fail("fell through to espeak")
    )
    announce._speak("Aufgabe fällig", "Backup ausführen")


def test_speech_prefers_a_system_engine(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/spd-say" if name == "spd-say" else None)
    command = announce.system_speech_command("Aufgabe fällig", "de")
    assert command[0] == "spd-say"
    assert command[-1] == "Aufgabe fällig"
    assert "de" in command


def test_speech_falls_back_to_pyttsx3_when_the_machine_has_no_engine(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert announce.system_speech_command("Aufgabe fällig", "de") is None


def test_speaking_runs_the_system_engine(monkeypatch):
    runs = []
    monkeypatch.setattr(announce, "_speak_with_piper", lambda text, lang: False)  # no neural voice
    monkeypatch.setattr(
        announce, "system_speech_command", lambda text, lang: ["spd-say", "--wait", text]
    )
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: runs.append(a[0]))
    announce._speak("Aufgabe fällig", "Backup ausführen")
    assert runs == [["spd-say", "--wait", "Aufgabe fällig. Backup ausführen"]]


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
