"""Which sound a recording is made of.

A dictation is the microphone. A meeting is the microphone *plus* what the
machine plays, because with headphones on the mic never hears the other
participants — see services/voice.py. The rules tested here: the configured
devices are the ones opened, a meeting without a configured system input stays
microphone-only, a loopback device that won't open costs the system sound and
not the meeting, and the two tracks are mixed rather than one replacing the
other.
"""

from __future__ import annotations

import sys
import time
import types

import numpy as np
import pytest

from guppi.services import voice
from guppi.services.voice import VoiceCapture


class FakeStream:
    """Records how it was opened and hands its frames to the callback."""

    opened: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.callback = kwargs["callback"]
        self.started = False
        self.closed = False
        FakeStream.opened.append(kwargs)

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def close(self) -> None:
        self.closed = True

    def feed(self, samples) -> None:
        self.callback(np.array(samples, dtype="float32").reshape(-1, 1), len(samples), None, None)


@pytest.fixture
def sounddevice(monkeypatch):
    """A sounddevice whose InputStream is a FakeStream, plus a device list."""
    FakeStream.opened = []
    module = types.ModuleType("sounddevice")
    module.InputStream = FakeStream
    module.query_devices = lambda: [
        {"name": "HD Webcam Mic", "max_input_channels": 1},
        {"name": "Speakers", "max_input_channels": 0},
        {"name": "Monitor of Speakers", "max_input_channels": 2},
    ]
    monkeypatch.setitem(sys.modules, "sounddevice", module)
    monkeypatch.setattr(VoiceCapture, "_require_audio_deps", staticmethod(lambda: None))
    return module


@pytest.fixture
def configured(monkeypatch):
    """Settings as a plain dict, so a test can say what is configured."""
    values: dict[str, str] = {}
    monkeypatch.setattr(voice.settings, "get", lambda key: values.get(key))
    return values


def _streams(capture: VoiceCapture) -> tuple[FakeStream, FakeStream | None]:
    return capture._stream, capture._system_stream


# --- which devices are opened ---------------------------------------------


def test_a_dictation_opens_the_microphone_only(sounddevice, configured):
    configured["system_audio_device"] = "Monitor of Speakers"

    capture = VoiceCapture()
    capture.begin_recording()

    assert len(FakeStream.opened) == 1
    assert _streams(capture)[1] is None


def test_an_unset_microphone_means_the_system_default(sounddevice, configured):
    VoiceCapture().begin_recording()

    assert FakeStream.opened[0]["device"] is None


def test_the_configured_microphone_is_the_one_opened(sounddevice, configured):
    configured["audio_input_device"] = "HD Webcam Mic"

    VoiceCapture().begin_recording()

    assert FakeStream.opened[0]["device"] == "HD Webcam Mic"


def test_a_meeting_also_opens_the_configured_system_input(sounddevice, configured):
    configured["audio_input_device"] = "HD Webcam Mic"
    configured["system_audio_device"] = "Monitor of Speakers"

    capture = VoiceCapture(system_audio=True)
    capture.begin_recording()

    assert [opened["device"] for opened in FakeStream.opened] == [
        "HD Webcam Mic",
        "Monitor of Speakers",
    ]
    assert all(stream.started for stream in _streams(capture))


def test_without_a_configured_system_input_a_meeting_stays_microphone_only(
    sounddevice, configured
):
    """The default: recording what the speakers play is switched on by hand."""
    capture = VoiceCapture(system_audio=True)
    capture.begin_recording()

    assert len(FakeStream.opened) == 1
    assert _streams(capture)[1] is None


def test_a_loopback_device_that_wont_open_costs_the_sound_not_the_meeting(
    sounddevice, configured, monkeypatch
):
    configured["system_audio_device"] = "Monitor of Speakers"
    errors: list[str] = []

    def fail_on_the_monitor(**kwargs):
        if kwargs["device"] == "Monitor of Speakers":
            raise OSError("device busy")
        return FakeStream(**kwargs)

    monkeypatch.setattr(sounddevice, "InputStream", fail_on_the_monitor)

    capture = VoiceCapture(system_audio=True, on_error=errors.append)
    capture.begin_recording()

    assert capture.recording  # the microphone is running
    assert _streams(capture)[1] is None
    assert errors and "device busy" in errors[0]


# --- what the transcription gets -------------------------------------------


def test_both_tracks_end_up_in_the_transcribed_audio(sounddevice, configured):
    mic = np.array([0.1, 0.2, 0.3], dtype="float32")
    system = np.array([0.5, 0.5, 0.5], dtype="float32")

    mixed = voice._mix([mic.reshape(-1, 1)], [system.reshape(-1, 1)])

    assert np.allclose(mixed, mic + system)


def test_the_shorter_track_is_padded_not_truncated(sounddevice, configured):
    """Two devices, two clocks: they never deliver the same sample count, and
    the tail of a meeting must not be cut to match a few milliseconds of drift."""
    mic = np.array([0.1, 0.1, 0.1, 0.1], dtype="float32")
    system = np.array([0.2, 0.2], dtype="float32")

    mixed = voice._mix([mic.reshape(-1, 1)], [system.reshape(-1, 1)])

    assert len(mixed) == 4
    assert np.allclose(mixed, [0.3, 0.3, 0.1, 0.1])


def test_a_mix_that_would_clip_is_scaled_down(sounddevice, configured):
    loud = np.array([0.9, -0.9], dtype="float32")

    mixed = voice._mix([loud.reshape(-1, 1)], [loud.reshape(-1, 1)])

    assert np.max(np.abs(mixed)) == pytest.approx(1.0)


def test_a_quiet_recording_is_not_scaled_up(sounddevice, configured):
    """Whisper takes the level as it is; normalizing a quiet mic gains nothing
    and only lifts the room noise with it."""
    quiet = np.array([0.01, -0.01], dtype="float32")

    mixed = voice._mix([quiet.reshape(-1, 1)], [quiet.reshape(-1, 1)])

    assert np.allclose(mixed, [0.02, -0.02])


def test_finishing_a_meeting_hands_both_tracks_to_the_transcription(
    sounddevice, configured, monkeypatch
):
    configured["system_audio_device"] = "Monitor of Speakers"
    handed: list = []
    monkeypatch.setattr(
        VoiceCapture,
        "_transcribe_and_enqueue",
        lambda self, frames, system_frames=None, snapshots=None, extra_text="": handed.append(
            (frames, system_frames, snapshots)
        ),
    )

    capture = VoiceCapture(system_audio=True)
    capture.begin_recording()
    mic_stream, system_stream = _streams(capture)
    mic_stream.feed([0.1, 0.1])
    system_stream.feed([0.2, 0.2])
    capture.finish_recording()

    frames, system_frames, _ = handed[0]
    assert np.allclose(np.concatenate(frames).flatten(), [0.1, 0.1])
    assert np.allclose(np.concatenate(system_frames).flatten(), [0.2, 0.2])
    assert mic_stream.closed and system_stream.closed


# --- the settings dropdowns ------------------------------------------------


def test_only_recording_devices_are_offered(sounddevice, configured):
    assert voice.list_input_devices() == ["HD Webcam Mic", "Monitor of Speakers"]


def test_the_monitor_input_is_what_gets_suggested(sounddevice, configured):
    assert voice.guess_system_audio_device() == "Monitor of Speakers"


def test_a_machine_without_a_loopback_source_gets_no_suggestion():
    assert voice.guess_system_audio_device(["HD Webcam Mic"]) is None


def test_a_host_without_sound_still_lets_the_settings_render(monkeypatch):
    """No extras installed, no sound server: an empty list, not a traceback."""
    module = types.ModuleType("sounddevice")
    module.query_devices = lambda: (_ for _ in ()).throw(OSError("no sound server"))
    monkeypatch.setitem(sys.modules, "sounddevice", module)

    assert voice.list_input_devices() == []


# --- review 2026-11-27: the device paths the web endpoints made reachable ----


def test_a_microphone_that_will_not_start_leaves_no_stream_running(sounddevice, configured, monkeypatch):
    """Finding 5: the system sound was already running when the microphone failed."""
    configured["system_audio_device"] = "Monitor of Speakers"
    made: list[FakeStream] = []

    class MicFails(FakeStream):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            made.append(self)

        def start(self) -> None:
            if self.kwargs["device"] != "Monitor of Speakers":
                raise OSError("device busy")
            super().start()

    monkeypatch.setattr(sounddevice, "InputStream", MicFails)
    capture = VoiceCapture(system_audio=True)

    with pytest.raises(voice.VoiceUnavailable, match="device busy"):
        capture.begin_recording()

    assert not capture.recording
    assert _streams(capture) == (None, None)
    assert all(stream.closed and not stream.started for stream in made)


def test_the_system_sound_reports_whether_it_is_heard(sounddevice, configured):
    configured["system_audio_device"] = "Monitor of Speakers"
    capture = VoiceCapture(system_audio=True)

    capture.begin_recording()

    assert capture.system_audio_open is True


def test_a_stream_that_fails_to_stop_still_hands_the_recording_over(sounddevice, configured, monkeypatch):
    """Finding 3: the transcription must start even when a device misbehaves at the end."""
    handed: list = []
    monkeypatch.setattr(
        VoiceCapture,
        "_transcribe_and_enqueue",
        lambda self, frames, system_frames=None, snapshots=None, extra_text="": handed.append(frames),
    )
    capture = VoiceCapture()
    capture.begin_recording()
    stream = capture._stream
    stream.feed([0.1, 0.2])

    def broken_stop() -> None:
        raise OSError("device vanished")

    stream.stop = broken_stop
    capture.finish_recording()
    capture.saved.wait(2)
    for _ in range(50):
        if handed:
            break
        time.sleep(0.01)

    assert handed and stream.closed
    assert not capture.recording
