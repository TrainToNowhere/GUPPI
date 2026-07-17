"""Push-to-talk voice capture (Phase 2): hotkey → local transcription → outbox.

Hold the configured global hotkey, speak, release: the recording is transcribed
locally with faster-whisper and enqueued like any typed capture — no audio ever
leaves the machine. Everything optional lives behind lazy imports so the app
runs fine without the `extras` dependencies installed.

Transcription takes seconds, so it runs on its own thread; the hotkey callbacks
themselves must return immediately or the listener blocks all key handling.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from workplanner.db.models import CaptureMode
from workplanner.i18n import get_language
from workplanner.services import capture as capture_service
from workplanner.services import settings

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
DEFAULT_HOTKEY = "<ctrl>+<alt>+space"
DEFAULT_WHISPER_MODEL = "small"
# Shorter recordings are accidental taps on the hotkey, not dictation.
MIN_RECORDING_SECONDS = 0.4


class VoiceUnavailable(RuntimeError):
    """The optional voice dependencies are missing or the hotkey is unusable."""


class VoiceCapture:
    """Global push-to-talk hotkey. Call start() once; stop() on shutdown."""

    def __init__(self, on_captured: Callable[[], None] | None = None):
        self.on_captured = on_captured
        self._listener = None
        self._stream = None
        self._frames: list = []
        self._lock = threading.Lock()
        self._model = None

    def start(self) -> None:
        try:
            from pynput import keyboard
        except ImportError as error:
            raise VoiceUnavailable(str(error)) from error
        self._require_audio_deps()

        combo = settings.get("voice_hotkey") or DEFAULT_HOTKEY
        try:
            keys = keyboard.HotKey.parse(combo)
        except ValueError as error:
            raise VoiceUnavailable(f"invalid hotkey {combo!r}: {error}") from error

        hotkey = _PushToTalkHotKey(keys, self._begin, self._finish)
        self._listener = keyboard.Listener(
            on_press=lambda key: hotkey.press(self._listener.canonical(key)),
            on_release=lambda key: hotkey.release(self._listener.canonical(key)),
        )
        self._listener.start()
        log.info("voice: push-to-talk armed on %s", combo)

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        self._finish()

    @staticmethod
    def _require_audio_deps() -> None:
        try:
            import sounddevice  # noqa: F401
            from faster_whisper import WhisperModel  # noqa: F401
        except ImportError as error:
            raise VoiceUnavailable(str(error)) from error

    # --- recording --------------------------------------------------------

    def _begin(self) -> None:
        import sounddevice as sd

        with self._lock:
            if self._stream is not None:
                return
            self._frames = []
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._fill
            )
            self._stream.start()

    def _fill(self, indata, frames, time_info, status) -> None:
        self._frames.append(indata.copy())

    def _finish(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
            if stream is None:
                return
            frames, self._frames = self._frames, []
        stream.stop()
        stream.close()
        threading.Thread(target=self._transcribe_and_enqueue, args=(frames,), daemon=True).start()

    def _transcribe_and_enqueue(self, frames: list) -> None:
        try:
            import numpy as np

            if not frames:
                return
            audio = np.concatenate(frames, axis=0).flatten()
            if len(audio) < SAMPLE_RATE * MIN_RECORDING_SECONDS:
                return
            text = self._transcribe(audio).strip()
            if not text:
                return
            capture_service.enqueue(text, CaptureMode.CAPTURE)
            if self.on_captured is not None:
                self.on_captured()
        except Exception:  # noqa: BLE001 — a failed dictation must not kill the listener
            log.exception("voice capture failed")

    def _transcribe(self, audio) -> str:
        from faster_whisper import WhisperModel

        if self._model is None:
            name = settings.get("whisper_model") or DEFAULT_WHISPER_MODEL
            self._model = WhisperModel(name, device="cpu", compute_type="int8")
        segments, _ = self._model.transcribe(audio, language=get_language(), vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments)


class _PushToTalkHotKey:
    """Combo tracker: pynput's own HotKey only signals activation, not release.

    Fed canonical keys from the listener; fires on_activate once the full combo
    is held and on_deactivate as soon as any of its keys goes back up.
    """

    def __init__(self, keys, on_activate: Callable[[], None], on_deactivate: Callable[[], None]):
        self._keys = set(keys)
        self._state: set = set()
        self._active = False
        self._on_activate = on_activate
        self._on_deactivate = on_deactivate

    def press(self, key) -> None:
        if key not in self._keys:
            return
        self._state.add(key)
        if self._state == self._keys and not self._active:
            self._active = True
            self._on_activate()

    def release(self, key) -> None:
        self._state.discard(key)
        if self._active and self._state != self._keys:
            self._active = False
            self._on_deactivate()
