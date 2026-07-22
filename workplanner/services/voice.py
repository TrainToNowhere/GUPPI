"""Click-to-record voice capture: mic button → local transcription → outbox.

Press the chat's mic button to start, press again to stop: the recording is
transcribed locally with faster-whisper and enqueued like any typed capture —
no audio ever leaves the machine. Everything optional lives behind lazy imports
so the app runs fine without the `extras` dependencies installed.

Transcription takes seconds, so it runs on its own thread; the button handler
returns immediately and the UI is updated through the on_captured/on_error
callbacks once the thread is done.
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
DEFAULT_WHISPER_MODEL = "small"
# Shorter recordings are accidental taps on the mic button, not dictation.
MIN_RECORDING_SECONDS = 0.4


class VoiceUnavailable(RuntimeError):
    """The optional voice dependencies are missing or the input device won't open."""


class VoiceCapture:
    """On-demand microphone recording driven by the chat mic button."""

    def __init__(
        self,
        on_captured: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        self.on_captured = on_captured
        self.on_error = on_error
        self._stream = None
        self._frames: list = []
        self._lock = threading.Lock()
        self._model = None

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def begin_recording(self) -> None:
        """Start recording. Raises VoiceUnavailable if the optional audio
        dependencies are missing or the input device won't open."""
        self._require_audio_deps()
        try:
            self._begin()
        except Exception as error:  # noqa: BLE001 — a busy/unsupported device must surface, not vanish
            raise VoiceUnavailable(f"{type(error).__name__}: {error}") from error

    def finish_recording(self) -> None:
        """Stop recording; transcription and enqueue run in the background."""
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
                self._report("voice.no_speech")
                return
            audio = np.concatenate(frames, axis=0).flatten()
            if len(audio) < SAMPLE_RATE * MIN_RECORDING_SECONDS:
                self._report("voice.no_speech")
                return
            text = self._transcribe(audio).strip()
            if not text:
                self._report("voice.no_speech")
                return
            capture_service.enqueue(text, CaptureMode.CAPTURE)
            if self.on_captured is not None:
                self.on_captured()
        except Exception as error:  # noqa: BLE001 — a failed dictation must not crash the app
            log.exception("voice capture failed")
            self._report("voice.failed", error=f"{type(error).__name__}: {error}")

    def _report(self, key: str, **kwargs: object) -> None:
        """Surface a transcription outcome to the UI, if a handler is wired."""
        if self.on_error is not None:
            from workplanner.i18n import t

            self.on_error(t(key, **kwargs))

    def _load_model(self, name: str):
        """Prefer the cached model: no network round-trip per session, and the
        app keeps working offline once the model is there (§ local-first).

        Progress bars are switched off because faster-whisper renders them
        through tqdm straight onto the terminal, which would scribble over a
        running TUI — and tqdm's write lock is a multiprocessing primitive.
        """
        from faster_whisper import WhisperModel

        try:
            from huggingface_hub.utils import disable_progress_bars

            disable_progress_bars()
        except ImportError:  # pragma: no cover — older hub versions
            pass

        try:
            return WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True)
        except Exception:  # noqa: BLE001 — not cached yet: fall back to downloading it
            log.info("whisper model %r not in the local cache, downloading", name)
            return WhisperModel(name, device="cpu", compute_type="int8")

    def _transcribe(self, audio) -> str:
        if self._model is None:
            self._model = self._load_model(settings.get("whisper_model") or DEFAULT_WHISPER_MODEL)
        segments, _ = self._model.transcribe(audio, language=get_language(), vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments)
