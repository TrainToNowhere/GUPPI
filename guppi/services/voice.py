"""Click-to-record voice capture: mic button → local transcription → outbox.

Press the chat's mic button to start, press again to stop: the recording is
transcribed locally with faster-whisper and enqueued like any typed capture —
no audio ever leaves the machine. Everything optional lives behind lazy imports
so the app runs fine without the `extras` dependencies installed.

Transcription takes seconds to minutes, so it runs on its own thread; the
button handler returns immediately. The recording does not wait for it: the
capture — with the audio on disk and playable — is put into the chat first, and
the transcript is published into the live buffer (services/stream.py) segment by
segment while whisper works. `on_started` says the bubble is there, `on_captured`
that the words are, `on_error` that nothing usable came out of it.

The same recorder serves two purposes, which is why it takes a mode: a
dictation (CAPTURE) is a spoken sentence and its audio is of no further
interest, a meeting (MEETING) is a recording the user wants back — it is
written to disk as a WAV and the capture keeps its path, so the chat can play
it like a voice note. Nothing else differs; both go through the same
transcription.

A meeting also has a second sound source. Dictation is the microphone and
nothing else, but in a video call half the conversation comes out of the
speakers, and with headphones on the microphone never hears it. So a meeting
recorder can open a second input — a monitor/loopback device carrying what the
machine plays — next to the microphone (`system_audio_device`). Which devices
those are is a setting, because only the user knows which of the machine's
inputs is the right one.

The two inputs are also what makes speaker attribution possible without a
diarization model: the microphone hears the user, the loopback hears everyone
else on the call. So each channel is transcribed on its own and the segments
are put back into one timeline in the order they were said, with the speaker
in front of each paragraph. The WAV written to disk stays the mix, because
playback should sound like the meeting and not like one side of it.

Over speakers the microphone hears the other side as well, and a channel that
contains both voices writes both voices down — that is where "the last words of
one speaker turn up under the other" came from. So the echo is taken out of the
microphone *before* transcription (without_echo), and the text-level net
(_drop_echoes) only has to catch what slipped through.
"""

from __future__ import annotations

import functools
import logging
import re
import threading
import time
import wave
from datetime import datetime
from typing import Callable

from guppi.db.models import CaptureMode
from guppi.i18n import get_language, t
from guppi import paths
from guppi.services import capture as capture_service
from guppi.services import settings
from guppi.services import stream

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
# large-v3-turbo rather than small: on German the difference is the difference
# between a transcript you correct and one you read, and it is a distilled
# large-v3 that still fits a 4 GB GPU. Runtime was the reason `small` was
# picked, and a desktop transcription nobody waits for is worth the accuracy.
DEFAULT_WHISPER_MODEL = "large-v3-turbo"

# The user's own words as a hint for whisper (journal E58): names, brands and
# loanwords it otherwise spells by ear — "Flyer" became "Flühe", "Müller"
# "Miller", "Teammeeting" "Tiermetting". With the words of the user's entries
# as hotwords the word errors on sentences about known things fell from 33 % to
# 8 %; sentences about anything else stayed where they were (17 %). Short on
# purpose: the hint shares whisper's small prompt window.
VOCABULARY_MAX_CHARS = 400
VOCABULARY_MIN_LETTERS = 4
# What the settings offer. Every name is a faster-whisper model id, downloaded
# on first use and cached afterwards — the choice costs disk and time, never
# privacy. Ordered by size; the English-only distil models are left out because
# the app is German first and they are worse at it than `medium`.
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3-turbo", "large-v3")
# Shorter recordings are accidental taps on the mic button, not dictation.
MIN_RECORDING_SECONDS = 0.4

# The two channels are the two sides of a conversation, so who spoke needs no
# model. A dictation has one channel and therefore no labels: "Ich:" in front
# of every sentence would be noise, not information.
SPEAKER_ME = "me"
SPEAKER_OTHERS = "others"
# How much of the shorter turn's words the longer one must share before a
# microphone turn counts as the loopback's echo rather than the user speaking.
ECHO_WORD_OVERLAP = 0.8
# Whisper's segment boundaries wobble by up to a second, so a leftover echo can
# sit just beside the turn it echoes. without_echo() removes the echo from the
# audio; this is the net for whatever slipped through.
ECHO_TIME_SLACK = 1.0

# One model per process, not one per recorder: the chat holds a dictation
# recorder and a meeting recorder side by side, and a whisper model is hundreds
# of megabytes — loading it twice would be paid in RAM for nothing.
_model_lock = threading.Lock()
_model_cache: dict[str, object] = {}

# How much of a recording has been heard, per capture, 0..1 — read by the chat
# bubble that shows the transcript growing. In memory like the live text: half a
# progress bar has no value after a restart.
_progress_lock = threading.Lock()
_progress: dict[int, float] = {}


def transcript_progress(capture_id: int) -> float | None:
    """Share of the recording transcribed so far, or None if nothing is running."""
    with _progress_lock:
        return _progress.get(capture_id)


def _set_progress(capture_id: int, value: float) -> None:
    with _progress_lock:
        _progress[capture_id] = min(1.0, max(0.0, value))


def _clear_progress(capture_id: int) -> None:
    with _progress_lock:
        _progress.pop(capture_id, None)


@functools.cache
def audio_available() -> bool:
    """Whether this machine can record natively: the audio extras import.

    Asked once per run — the chat polls the status, and extras installed later
    need a restart anyway."""
    try:
        VoiceCapture._require_audio_deps()
    except VoiceUnavailable:
        return False
    return True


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
        system_audio: bool = False,
        on_started: Callable[[], None] | None = None,
        screen_watch: bool = True,
    ):
        self.on_captured = on_captured
        self.on_error = on_error
        # The recording is in the chat (and playable) before the first word of
        # it has been decoded.
        self.on_started = on_started
        self.mode = mode
        self.keep_audio = keep_audio
        # Whether this recorder also picks up what the machine plays. Only a
        # meeting wants that; a dictation is one person talking into a mic.
        self.system_audio = system_audio
        # Whether the recorder photographs the screen itself. Off when the
        # browser takes the meeting's pictures and this recorder only listens.
        self.screen_watch = screen_watch
        self._stream = None
        self._system_stream = None
        self._frames: list = []
        self._system_frames: list = []
        self._lock = threading.Lock()
        self._started_at: datetime | None = None
        # Snapshots of the shared screen taken during this recording. Held in
        # memory until the recording is on disk: the capture row — the thing
        # they are filed under — does not exist before that.
        self._snapshots: list = []
        # The thread that checks the screen by itself while a meeting records
        # (see _watch_screen), and the flag that stops it.
        self._screen_watch: threading.Thread | None = None
        self._screen_stop = threading.Event()
        # Set once the recording has left memory — its capture written, or the
        # recording given up. The app waits for it when it closes mid-meeting.
        self.saved = threading.Event()

    @property
    def recording(self) -> bool:
        return self._stream is not None

    @property
    def system_audio_open(self) -> bool:
        """Whether what the machine plays is being recorded too — without it a
        meeting transcript cannot tell the speakers apart."""
        return self._system_stream is not None

    @property
    def elapsed_seconds(self) -> float:
        """How long the current recording has been running — a meeting is
        recorded for minutes, and a running recording has to show it."""
        if self._started_at is None:
            return 0.0
        return (datetime.now() - self._started_at).total_seconds()

    @property
    def snapshots(self) -> list:
        """Pictures of the screen taken during the current recording."""
        return list(self._snapshots)

    def take_snapshot(self):
        """Photograph the screen and read its text, for this recording.

        Blocking (about two and a half seconds, most of it OCR), so the caller
        runs it off the UI thread. Raises screens.ScreenUnavailable when there
        is no portal or no permission — the caller says so in the chat.
        """
        from guppi.services import screens

        shot = screens.take()
        with self._lock:
            self._snapshots.append(shot)
        return shot

    def add_picture(self, png: bytes):
        """A picture from somewhere else — the clipboard — for this recording."""
        from guppi.services import screens

        shot = screens.snapshot_of(png)
        with self._lock:
            self._snapshots.append(shot)
        return shot

    def _start_screen_watch(self) -> None:
        """Check the screen by itself while a meeting records, if it is asked for.

        A picture every interval would document nothing but the fact that the
        screen exists; a picture when it *changed* documents the meeting. So the
        watcher only photographs a screen that moved on (see
        screens.looks_different) — and at most every `screen_auto` seconds,
        which is also how often it looks.
        """
        from guppi.services import screens

        interval = screens.auto_interval() if self.mode is CaptureMode.MEETING else 0.0
        if not interval:
            return
        self._screen_stop = threading.Event()
        self._screen_watch = threading.Thread(
            target=self._watch_screen, args=(self._screen_stop, interval), daemon=True
        )
        self._screen_watch.start()

    def apply_screen_auto(self) -> None:
        """Turn the automatic pictures on or off for the recording that runs.

        The switch sits in the chat, next to the mode — a meeting where nobody
        shares a screen wants it off without a walk through the settings, and
        it has to take effect now, not at the next recording.
        """
        from guppi.services import screens

        if not self.recording:
            return  # nothing to switch; the next begin_recording reads the setting
        if screens.auto_interval():
            if self._screen_watch is None:
                self._start_screen_watch()
        else:
            self._stop_screen_watch()

    def _stop_screen_watch(self) -> None:
        """Stop the watcher and wait for it — it may be in the middle of a
        picture, and one more of those after the meeting ended belongs to
        nothing."""
        self._screen_stop.set()
        watch, self._screen_watch = self._screen_watch, None
        if watch is not None:
            watch.join(timeout=2.0)

    def _watch_screen(self, stop: threading.Event, interval: float) -> None:
        from guppi.services import screens

        previous = None  # what the screen looked like at the last look
        kept = 0
        while not stop.wait(interval):
            try:
                png, mark = screens.frame()
            except Exception:  # noqa: BLE001 — a watcher must never end the meeting
                log.warning("automatic screen check failed", exc_info=True)
                continue
            if previous is None:
                # The first look is the yardstick, not a change: a meeting that
                # shows the same picture for an hour is not worth a photo.
                previous = mark
                continue
            changed = screens.looks_different(previous, mark)
            previous = mark
            if not changed:
                continue
            if kept >= screens.MAX_AUTO_SNAPSHOTS:
                # A video call changes every frame; the cap is what stops that
                # from becoming a screen recording.
                continue
            try:
                shot = screens.snapshot_of(png)
            except Exception:  # noqa: BLE001
                log.warning("automatic screen reading failed", exc_info=True)
                continue
            kept += 1
            with self._lock:
                self._snapshots.append(shot)
            if stop.is_set():
                return

    def begin_recording(self) -> None:
        """Start recording. Raises VoiceUnavailable if the optional audio
        dependencies are missing or the input device won't open."""
        self._require_audio_deps()
        with self._lock:
            self._snapshots = []
        if self.screen_watch:
            self._start_screen_watch()
        try:
            self._begin()
        except Exception as error:  # noqa: BLE001 — a busy/unsupported device must surface, not vanish
            raise VoiceUnavailable(f"{type(error).__name__}: {error}") from error

    def finish_recording(self, extra_text: str = "") -> None:
        """Stop recording; transcription and enqueue run in the background.

        `extra_text` follows the transcript after a blank line — the screen
        notes the browser read during the meeting, as its own path adds them.
        """
        self._finish(extra_text)

    @staticmethod
    def _require_audio_deps() -> None:
        try:
            import sounddevice  # noqa: F401
            from faster_whisper import WhisperModel  # noqa: F401
        except (ImportError, OSError) as error:  # OSError: sounddevice without PortAudio
            raise VoiceUnavailable(str(error)) from error

    # --- recording --------------------------------------------------------

    def _begin(self) -> None:
        import sounddevice as sd

        with self._lock:
            if self._stream is not None:
                return
            self._frames = []
            self._system_frames = []
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                device=_device_setting("audio_input_device"),
                callback=self._fill,
            )
            system_device = _device_setting("system_audio_device") if self.system_audio else None
            if system_device is not None:
                # Opened second and separately: a machine without a working
                # loopback source must still record the microphone, so a
                # failure here costs the system sound, not the meeting.
                try:
                    self._system_stream = sd.InputStream(
                        samplerate=SAMPLE_RATE,
                        channels=1,
                        dtype="float32",
                        device=system_device,
                        callback=self._fill_system,
                    )
                    self._system_stream.start()
                except Exception as error:  # noqa: BLE001
                    log.warning("system audio device %r won't open: %s", system_device, error)
                    self._system_stream = None
                    self._report(
                        "voice.system_audio.failed", error=f"{type(error).__name__}: {error}"
                    )
            try:
                self._stream.start()
            except Exception:
                # Nothing may keep recording behind a start that failed: the
                # system sound is already running (review finding 5).
                for opened in (self._system_stream, self._stream):
                    _close_quietly(opened)
                self._stream = self._system_stream = None
                raise
            self._started_at = datetime.now()

    def _fill(self, indata, frames, time_info, status) -> None:
        self._frames.append(indata.copy())

    def _fill_system(self, indata, frames, time_info, status) -> None:
        self._system_frames.append(indata.copy())

    def _finish(self, extra_text: str = "") -> None:
        self._stop_screen_watch()
        with self._lock:
            stream, self._stream = self._stream, None
            system_stream, self._system_stream = self._system_stream, None
            if stream is None:
                return
            frames, self._frames = self._frames, []
            system_frames, self._system_frames = self._system_frames, []
            snapshots, self._snapshots = self._snapshots, []
            self._started_at = None
        # A device that fails to stop must not cost the recording: the frames
        # are already taken, and the transcription starts regardless.
        for open_stream in (stream, system_stream):
            _close_quietly(open_stream)
        threading.Thread(
            target=self._transcribe_and_enqueue,
            args=(frames, system_frames, snapshots, extra_text),
            daemon=True,
        ).start()

    def _transcribe_and_enqueue(
        self,
        frames: list,
        system_frames: list | None = None,
        snapshots: list | None = None,
        extra_text: str = "",
    ) -> None:
        capture = None
        try:
            if not frames and not system_frames:
                self._report("voice.no_speech")
                return
            # One track per sound source, padded to a common length. They are
            # transcribed separately — that is what tells the two speakers
            # apart — while the WAV keeps the mix, because playback should
            # sound like the meeting and not like one side of it.
            sources = _aligned(_sources(frames, system_frames))
            audio = _mix(frames, system_frames)
            if len(audio) < SAMPLE_RATE * MIN_RECORDING_SECONDS:
                self._report("voice.no_speech")
                return
            # Written before the transcription, not after: whisper on a long
            # meeting runs for minutes, and a crash in it must not be what
            # decides whether the recording exists.
            audio_path = _write_wav(audio) if self.keep_audio else None
            seconds = len(audio) / SAMPLE_RATE
            # The bubble comes first. The audio is on disk and can be listened
            # to while the transcript is still being written — waiting for the
            # last word before showing the recording is what made a long
            # meeting look like nothing happened.
            capture = capture_service.start_recording(
                self.mode,
                audio_path=audio_path,
                # The length is a fact about the recording, kept or not: it is
                # what marks the bubble as spoken once the file is gone (1409).
                audio_seconds=seconds,
                snapshots=snapshots or [],
            )
            # The audio and its bubble exist: what the app waits for at closing.
            self.saved.set()
            if self.on_started is not None:
                self.on_started()
            text = self._transcribe_live(capture.id, sources, seconds).strip()
            if not text:
                if self.keep_audio:
                    # A meeting the chat announced stays there, failed, with its
                    # recording to play (review finding 7).
                    capture_service.fail_recording(capture.id, t("voice.no_speech"))
                else:
                    capture_service.discard_recording(capture.id)
                self._report("voice.no_speech")
                return
            if extra_text.strip():
                text = f"{text}\n\n{extra_text.strip()}"
            capture_service.finish_transcript(capture.id, text)
            if self.on_captured is not None:
                self.on_captured()
        except Exception as error:  # noqa: BLE001 — a failed dictation must not crash the app
            log.exception("voice capture failed")
            if capture is not None:
                # The bubble is already on screen; leaving it at "transcribing…"
                # would wait for a thread that has died.
                capture_service.fail_recording(capture.id, f"{type(error).__name__}: {error}")
            self._report("voice.failed", error=f"{type(error).__name__}: {error}")
        finally:
            self.saved.set()

    def _report(self, key: str, **kwargs: object) -> None:
        """Surface a transcription outcome to the UI, if a handler is wired."""
        if self.on_error is not None:
            from guppi.i18n import t

            self.on_error(t(key, **kwargs))

    @staticmethod
    def _load_model(name: str):
        """Prefer the cached model: no network round-trip per session, and the
        app keeps working offline once the model is there (§ local-first).

        Progress bars are switched off because faster-whisper renders them
        through tqdm straight onto whatever stdout it finds — noise in a log
        nobody asked for, and tqdm's write lock is a multiprocessing primitive.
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
        # The NPU when there is one (E73: as accurate, far faster under load,
        # and the CPU stays free) — unless the settings say CPU. While the NPU
        # compiles the first time (minutes), the CPU answers.
        if (settings.get("whisper_device") or "auto") != "cpu":
            from guppi.services import whisper_npu

            npu = whisper_npu.ready_model(name)
            if npu is not None:
                return npu
        with _model_lock:
            if name not in _model_cache:
                # A switch in the settings drops what is in RAM: the models are
                # large (1.6 GB for the default one) and only the configured one
                # is ever used again. A transcription still running keeps its
                # own reference and finishes on the model it started with.
                _model_cache.clear()
                _model_cache[name] = self._load_model(name)
            return _model_cache[name]

    def _segments(self, audio) -> list[tuple[float, float, str]]:
        """Where what was said, for one track — start, end, text.

        `condition_on_previous_text` is off on purpose: it carries the previous
        window into the next one, which is what makes whisper repeat a sentence
        for minutes when a meeting drifts into a topic it has already heard.
        """
        segments, _ = self._model().transcribe(
            audio,
            language=get_language(),
            vad_filter=True,
            condition_on_previous_text=False,
            vad_parameters={"min_silence_duration_ms": 500},
            # Word times rather than segment times: whisper starts a segment at
            # the top of a stretch of silence, so a sentence spoken a second
            # into the recording can carry a start of zero — and the two
            # channels are ordered by exactly that number.
            word_timestamps=True,
            hotwords=vocabulary() or None,
        )
        return list(_segments_of(segments))

    def _segment_stream(self, audio):
        """The same segments, but yielded while whisper decodes them."""
        segments, _ = self._model().transcribe(
            audio,
            language=get_language(),
            vad_filter=True,
            condition_on_previous_text=False,
            vad_parameters={"min_silence_duration_ms": 500},
            word_timestamps=True,
            hotwords=vocabulary() or None,
        )
        yield from _segments_of(segments)

    def _transcribe_live(self, capture_id: int, sources: list[tuple[str, object]], seconds: float) -> str:
        """Transcribe every channel and publish the text while it grows.

        Whisper hands its segments over one at a time — the generator is only
        consumed as it decodes — so each segment is rendered into the transcript
        so far and written to the live buffer the chat polls, with the share of
        the recording heard so far as progress. Each channel is transcribed in
        full (that is what tells the two speakers apart), so the progress counts
        across them: the second pass is not a step backwards.
        """
        # The other side bleeds into the microphone over speakers; removing it
        # here means no caller can forget it, and whisper never sees a channel
        # that holds both voices.
        sources = _debleed(sources)
        labelled = not (len(sources) == 1 and sources[0][0] == SPEAKER_ME)
        total = max(seconds, 0.001) * max(1, len(sources))
        heard = 0.0
        turns: list[tuple[float, float, str, str]] = []
        try:
            for index, (speaker, track) in enumerate(sources):
                for start, end, text in self._segment_stream(track):
                    turns.append((start, end, speaker, text))
                    heard = index * seconds + min(end, seconds)
                    _set_progress(capture_id, heard / total)
                    stream.publish(capture_id, _live_text(turns, labelled))
                _set_progress(capture_id, ((index + 1) * seconds) / total)
        finally:
            stream.finish(capture_id)
            _clear_progress(capture_id)
        if not labelled:
            return " ".join(text for _, _, _, text in turns)
        return _render_turns(_drop_echoes(turns))


def _close_quietly(stream) -> None:
    """Stop and close one input stream; a device that fails is logged, not raised."""
    if stream is None:
        return
    try:
        stream.stop()
    except Exception as error:  # noqa: BLE001
        log.warning("audio stream would not stop: %s", error)
    finally:
        try:
            stream.close()
        except Exception as error:  # noqa: BLE001
            log.warning("audio stream would not close: %s", error)


def _device_setting(key: str):
    """The configured device for `key`, as sounddevice wants it.

    Stored as the device name rather than its index: indices are renumbered
    whenever a USB headset is plugged in, and a setting that silently starts
    recording a different device is worse than one that fails loudly. Empty
    means "whatever the system default is" for the microphone, and "off" for
    the system sound — which is why this returns None for both and the caller
    decides what that means.
    """
    name = (settings.get(key) or "").strip()
    return name or None


def list_input_devices() -> list[str]:
    """Names of the machine's recording devices, for the settings dropdowns.

    Returns an empty list when the audio extras are missing or the host has no
    sound at all — the settings form has to render either way.
    """
    try:
        import sounddevice as sd

        devices = sd.query_devices()
    except Exception as error:  # noqa: BLE001 — no extras, no sound server, no devices
        log.info("cannot list input devices: %s", error)
        return []
    names: list[str] = []
    for device in devices:
        if device.get("max_input_channels", 0) > 0 and device["name"] not in names:
            names.append(device["name"])
    return names


def guess_system_audio_device(names: list[str] | None = None) -> str | None:
    """The input that most likely carries what the machine plays.

    On PipeWire/PulseAudio every output has a `.monitor` source, on Windows a
    loopback device says so in its name. A guess, offered as the default in the
    settings — the user overrides it if the machine has several.
    """
    candidates = list_input_devices() if names is None else names
    for marker in ("monitor", "loopback", "stereomix", "stereo mix", "was aus den"):
        for name in candidates:
            if marker in name.lower():
                return name
    return None


def _sources(frames: list, system_frames: list | None = None) -> list[tuple[str, object]]:
    """One mono track per sound source, with the speaker it belongs to.

    The microphone is the user; the second input carries what the machine
    plays, which is everyone else on the call. A source that recorded nothing
    drops out, so a failed loopback device leaves a plain microphone track
    rather than an empty one next to it.
    """
    import numpy as np

    sources = []
    for speaker, parts in ((SPEAKER_ME, frames), (SPEAKER_OTHERS, system_frames)):
        if parts:
            sources.append((speaker, np.concatenate(parts, axis=0).flatten()))
    return sources


def _aligned(sources: list[tuple[str, object]]) -> list[tuple[str, object]]:
    """The tracks padded to a common length.

    The two streams are independent devices with independent clocks, so they
    never deliver exactly the same number of samples; the shorter one is padded
    rather than truncated, because dropping the tail of a meeting to match a
    clock drift of a few milliseconds is the one outcome nobody wants.
    """
    import numpy as np

    if not sources:
        return []
    length = max(len(track) for _, track in sources)
    return [
        (speaker, np.pad(track, (0, length - len(track))))
        for speaker, track in sources
    ]


def _mix_tracks(tracks: list):
    """Summed and divided by the peak only when the sum would clip: whisper
    takes the level as it is, and scaling a quiet recording down for no reason
    costs recognition."""
    import numpy as np

    if not tracks:
        return np.zeros(0, dtype="float32")
    if len(tracks) == 1:
        return tracks[0]
    mixed = sum(tracks)
    peak = float(np.max(np.abs(mixed))) if len(mixed) else 0.0
    return mixed / peak if peak > 1.0 else mixed


def _mix(frames: list, system_frames: list | None = None):
    """One mono track out of the microphone and the system sound — what the
    recording plays back as, and what a single-channel transcription hears."""
    return _mix_tracks([track for _, track in _aligned(_sources(frames, system_frames))])


# How much of the other side may be subtracted from the microphone before the
# subtraction is more likely to be a misconfiguration than an echo: below the
# floor there is nothing to remove, above the ceiling the "loopback" is
# delivering the same signal as the microphone, and subtracting would silence
# the user instead of the echo.
ECHO_GAIN_FLOOR = 0.05
ECHO_GAIN_CEILING = 0.9
# ... and how much of the microphone's energy the cleaned track has to keep.
ECHO_MIN_REST = 0.05


def without_echo(mic, system):
    """Take the other side out of the microphone track. Returns (track, gain).

    Over speakers the microphone records the other participants as well —
    quieter, and a moment later. Whisper then writes their sentences down
    twice: once as "Andere" from the loopback and once as "Ich" from the
    microphone, which is why the last words of one speaker used to turn up
    under the other. The two channels describe the same timeline, so the loud
    copy can be subtracted from the quiet one:

        cleaned = mic - a * system

    `a` is fitted by least squares over the whole recording. The user's own
    voice is uncorrelated with the other side, so it drops out of that
    estimate — what remains is the gain of the room.

    With headphones `a` comes out at ~0 and nothing is subtracted. A loopback
    that delivers the same signal as the microphone would come out at ~1: that
    is not an echo but a doubled channel, so the subtraction is skipped (see
    the constants above) — losing the whole "Ich" channel would be far worse
    than a few duplicated sentences.
    """
    import numpy as np

    energy = float(np.dot(system, system))
    if energy <= 0:
        return mic, 0.0
    gain = float(np.dot(mic, system)) / energy
    if not (ECHO_GAIN_FLOOR <= gain <= ECHO_GAIN_CEILING):
        return mic, gain
    cleaned = mic - gain * system
    if float(np.dot(cleaned, cleaned)) < ECHO_MIN_REST * float(np.dot(mic, mic)):
        log.info("not removing a %.2f echo: it would swallow the microphone", gain)
        return mic, gain
    return cleaned, gain


def _debleed(sources: list[tuple[str, object]]) -> list[tuple[str, object]]:
    """Each source without the other one's copy of it.

    Only the microphone can pick up the other side — a loopback is a digital
    tap of what the machine plays and cannot hear the room — so the system
    track is left exactly as recorded.
    """
    tracks = dict(sources)
    mic, system = tracks.get(SPEAKER_ME), tracks.get(SPEAKER_OTHERS)
    if mic is None or system is None or len(mic) != len(system):
        return sources
    cleaned, gain = without_echo(mic, system)
    if cleaned is mic:
        return sources
    log.info("removed a %.2f echo of the system sound from the microphone", gain)
    return [
        (speaker, cleaned if speaker == SPEAKER_ME else track) for speaker, track in sources
    ]


def _segments_of(segments):
    """(start, end, text) for the segments that carry words."""
    for segment in segments:
        text = segment.text.strip()
        if text:
            yield _spoken_at(segment), segment.end, text


def _live_text(turns: list[tuple[float, float, str, str]], labelled: bool) -> str:
    """The transcript as far as it is — labelled by speaker, or plain."""
    if not labelled:
        return " ".join(text for _, _, _, text in turns)
    return _render_turns(_drop_echoes(turns))


def _spoken_at(segment) -> float:
    """When the first word was said, or the segment's own start without words."""
    words = getattr(segment, "words", None)
    return words[0].start if words else segment.start


def _words(text: str) -> set[str]:
    return {word for word in re.split(r"[^\w']+", text.lower()) if word}


def _same_words(one: str, other: str) -> bool:
    """Whether two segments carry the same words — the echo test. Compared as
    words rather than as strings, because the same sentence through a room and
    through a loopback comes back punctuated differently."""
    first, second = _words(one), _words(other)
    if not first or not second:
        return False
    return len(first & second) / min(len(first), len(second)) >= ECHO_WORD_OVERLAP


def _drop_echoes(turns: list[tuple[float, float, str, str]]) -> list[tuple[float, float, str, str]]:
    """Drop what the microphone only repeated from the system sound.

    With speakers instead of headphones the microphone hears the other
    participants too, so their sentences would appear on both channels — once
    as "Andere", once as "Ich". A microphone turn that says the same words as
    an overlapping system turn is that echo and goes. A turn with words of its
    own stays even when it overlaps, because that is the user talking at the
    same time, and losing it would lose the half of the meeting that was not
    written down anywhere else.
    """
    others = [
        (start, end, text)
        for start, end, speaker, text in turns
        if speaker == SPEAKER_OTHERS
    ]
    kept = []
    for turn in turns:
        start, end, speaker, text = turn
        echoed = speaker == SPEAKER_ME and any(
            start < other_end + ECHO_TIME_SLACK
            and other_start < end + ECHO_TIME_SLACK
            and _same_words(text, other_text)
            for other_start, other_end, other_text in others
        )
        if not echoed:
            kept.append(turn)
    return kept


def _render_turns(turns: list[tuple[float, float, str, str]]) -> str:
    """Speaker turns as labelled paragraphs, in the order they were said.

    Consecutive segments of the same speaker are joined: whisper cuts a
    monologue into twenty segments of a few words, and twenty lines with the
    same label in front of them read like twenty interruptions. Long stretches
    of one voice become one paragraph again — which is what it was.
    """
    blocks: list[tuple[str, list[str]]] = []
    for _, _, speaker, text in sorted(turns, key=lambda turn: turn[0]):
        if blocks and blocks[-1][0] == speaker:
            blocks[-1][1].append(text)
        else:
            blocks.append((speaker, [text]))
    return "\n".join(
        f"{_speaker_label(speaker)}: {' '.join(texts)}" for speaker, texts in blocks
    )


def _speaker_label(speaker: str) -> str:
    return t("meeting.speaker.me") if speaker == SPEAKER_ME else t("meeting.speaker.others")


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


def vocabulary() -> str:
    """The words the user's open entries use, newest first, then their tags.

    Local data only, handed to the local model: nothing leaves the machine.
    Done and archived entries are left out — they are what the user talked
    about, not what they are about to say.
    """
    from sqlalchemy import select

    from guppi.db.engine import session
    from guppi.db.models import Item

    try:
        with session() as s:
            rows = s.execute(
                select(Item.title, Item.tags)
                .where(Item.archived_at.is_(None), Item.done.is_(False))
                .order_by(Item.updated_at.desc())
                .limit(200)
            ).all()
    except Exception:  # noqa: BLE001 — the hint is optional; a locked database must not cost the transcript
        log.warning("no vocabulary for whisper: the entries could not be read", exc_info=True)
        return ""
    titles = [title or "" for title, _ in rows]
    tags = [tag for _, row_tags in rows for tag in (row_tags or [])]
    seen: set[str] = set()
    words: list[str] = []
    length = 0
    for word in re.findall(r"[\wäöüÄÖÜß][\wäöüÄÖÜß-]*", " ".join(titles + tags)):
        key = word.casefold()
        # A word with a digit (a ticket key "WEB-101", "A5", a year) helps whisper
        # nothing and would crowd out the words it mishears.
        if len(word) < VOCABULARY_MIN_LETTERS or key in seen or any(ch.isdigit() for ch in word):
            continue
        if length + len(word) + 2 > VOCABULARY_MAX_CHARS:
            break
        seen.add(key)
        words.append(word)
        length += len(word) + 2
    return ", ".join(words)


def transcribe_file(path: str) -> tuple[str, float]:
    """Transcribe one uploaded audio file (the web frontend's microphone).

    The native recorder captures device streams into numpy frames; a browser
    hands over an encoded blob instead. This is the same Whisper model and the
    same settings, applied to the file the browser produced — except the word
    times: they order two speakers of a meeting, and this file is joined into
    one text, so they would only cost time (~13 %, E58).
    """
    from guppi import device

    if device.on_android():
        # No faster-whisper on the phone: the cloud transcribes (task 1636).
        return device.transcribe(path, get_language())
    started = time.monotonic()
    hint = vocabulary()
    recorder = VoiceCapture()
    segments, info = recorder._model().transcribe(
        path,
        language=get_language(),
        vad_filter=True,
        condition_on_previous_text=False,
        vad_parameters={"min_silence_duration_ms": 500},
        word_timestamps=False,
        hotwords=hint or None,
    )
    text = " ".join(segment.text.strip() for segment in segments if segment.text.strip())
    duration = float(getattr(info, "duration", 0.0) or 0.0)
    # One line per dictation, counts only: until now the log said nothing about
    # it, so "it did not work" left no trace to follow (E58).
    log.info(
        "transcribed %.1f s of audio in %.1f s: %d words (vocabulary %d chars)",
        duration, time.monotonic() - started, len(text.split()), len(hint),
    )
    return text, duration
