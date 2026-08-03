"""Click-to-record voice capture: mic button → local transcription → outbox.

Press the chat's mic button to start, press again to stop: the recording is
transcribed locally with faster-whisper and enqueued like any typed capture —
no audio ever leaves the machine. Everything optional lives behind lazy imports
so the app runs fine without the `extras` dependencies installed.

Transcription takes seconds, so it runs on its own thread; the button handler
returns immediately and the UI is updated through the on_captured/on_error
callbacks once the thread is done.

The same recorder serves two purposes, which is why it takes a mode: a
dictation (CAPTURE) is a spoken sentence and its audio is of no further
interest, a meeting (MEETING) is a recording the user wants back — it is
written to disk as a WAV and the capture keeps its path, so the chat can play
it like a voice note. Nothing else differs; both go through the same
transcription.
"""

from __future__ import annotations

import logging
import threading
import wave
from datetime import datetime
from pathlib import Path
from typing import Callable

from mindunload.db.models import CaptureMode
from mindunload.i18n import get_language
from mindunload import paths
from mindunload.services import capture as capture_service
from mindunload.services import settings

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
DEFAULT_WHISPER_MODEL = "small"
# Shorter recordings are accidental taps on the mic button, not dictation.
MIN_RECORDING_SECONDS = 0.4

# One model per process, not one per recorder: the chat holds a dictation
# recorder and a meeting recorder side by side, and a whisper model is hundreds
# of megabytes — loading it twice would be paid in RAM for nothing.
_model_lock = threading.Lock()
_model_cache: dict[str, object] = {}


class VoiceUnavailable(RuntimeError):
    """The optional voice dependencies are missing or the input device won't open."""


class VoiceCapture:
    """On-demand microphone recording driven by the chat mic button."""

    def __init__(
        self,
        on_captured: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        mode: CaptureMode = CaptureMode.CAPTURE,
        keep_audio: bool = False,
    ):
        self.on_captured = on_captured
        self.on_error = on_error
        self.mode = mode
        self.keep_audio = keep_audio
        self._stream = None
        self._frames: list = []
        self._lock = threading.Lock()
        self._started_at: datetime | None = None

    @property
    def recording(self) -> bool:
        return self._stream is not None

    @property
    def elapsed_seconds(self) -> float:
        """How long the current recording has been running — a meeting is
        recorded for minutes, and a running recording has to show it."""
        if self._started_at is None:
            return 0.0
        return (datetime.now() - self._started_at).total_seconds()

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
            self._started_at = datetime.now()

    def _fill(self, indata, frames, time_info, status) -> None:
        self._frames.append(indata.copy())

    def _finish(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
            if stream is None:
                return
            frames, self._frames = self._frames, []
            self._started_at = None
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
            # Written before the transcription, not after: whisper on a long
            # meeting runs for minutes, and a crash in it must not be what
            # decides whether the recording exists.
            audio_path = _write_wav(audio) if self.keep_audio else None
            text = self._transcribe(audio).strip()
            if not text:
                if audio_path is not None:
                    Path(audio_path).unlink(missing_ok=True)
                self._report("voice.no_speech")
                return
            capture_service.enqueue(
                text,
                self.mode,
                audio_path=audio_path,
                audio_seconds=len(audio) / SAMPLE_RATE if audio_path else None,
            )
            if self.on_captured is not None:
                self.on_captured()
        except Exception as error:  # noqa: BLE001 — a failed dictation must not crash the app
            log.exception("voice capture failed")
            self._report("voice.failed", error=f"{type(error).__name__}: {error}")

    def _report(self, key: str, **kwargs: object) -> None:
        """Surface a transcription outcome to the UI, if a handler is wired."""
        if self.on_error is not None:
            from mindunload.i18n import t

            self.on_error(t(key, **kwargs))

    @staticmethod
    def _load_model(name: str):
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

    def _model(self):
        name = settings.get("whisper_model") or DEFAULT_WHISPER_MODEL
        with _model_lock:
            if name not in _model_cache:
                _model_cache[name] = self._load_model(name)
            return _model_cache[name]

    def _transcribe(self, audio) -> str:
        segments, _ = self._model().transcribe(audio, language=get_language(), vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments)


def _write_wav(audio) -> str:
    """Store the recording as a 16-bit mono WAV next to the database.

    Plain `wave` from the stdlib rather than soundfile: the audio extras are
    optional enough as it is, and a WAV is what every player on every desktop
    opens without a codec.
    """
    import numpy as np

    path = paths.recordings_dir() / f"meeting-{datetime.now():%Y%m%d-%H%M%S}.wav"
    samples = np.clip(audio, -1.0, 1.0)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes((samples * 32767).astype(np.int16).tobytes())
    return str(path)
