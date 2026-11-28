"""Speech recognition on the NPU — the same Whisper, on the chip the CPU and the graphics card do not need (E73).

Measured on this machine (Intel Meteor Lake NPU, OpenVINO 2026.4, large-v3-turbo int8, eight known sentences): the
same word error rate as faster-whisper on the CPU (0.27 vs 0.26), a real-time factor of 0.38 against 2.14 for the
CPU while colibri was reading a long prompt — and 0.5 s of CPU time for 13.5 s of work. The CPU stays free for the
language models.

The interface is faster-whisper's: `transcribe(audio, language=…, …)` returns segments (start, end, text, words)
and an info with the duration, so voice.py's meeting, live and dictation paths work unchanged. Three things differ
and are handled here:

* **Silence.** OpenVINO's pipeline has no voice-activity filter; whisper invents text in silence. The speech spans
  come from faster-whisper's own VAD, and each span is transcribed on its own, its times shifted into the
  recording — so a segment starts where speech starts, which is what orders two speakers in a meeting.
* **Word times and hints fail on the NPU** (its shapes are fixed: `roi_end <= max_dim`). Word times are left out —
  voice.py falls back to the segment start. Hotwords and an initial prompt are left out too: the vocabulary of E58
  helps only on the CPU.
* **The first compile takes five minutes** (300 s, 343 s of CPU, for large-v3-turbo); the compiled blob is cached
  (`CACHE_DIR`, ~2 GB), and later loads take ~6 s. The compile runs in the background; until it is done, the CPU
  answers. Nobody waits for the NPU.

The model is OpenVINO's export of the same Whisper (`OpenVINO/whisper-<name>-int8-ov`), fetched by `make npu`;
without it, or without an NPU, or with OpenVINO missing, everything stays on the CPU.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from guppi import paths

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
REPO = "OpenVINO/whisper-{name}-int8-ov"

_lock = threading.Lock()
_ready: dict[str, "NpuWhisper"] = {}
_compiling: dict[str, threading.Thread] = {}
_failed: set[str] = set()


def model_dir(name: str) -> Path:
    return paths.data_dir() / "openvino" / f"whisper-{name}-int8-ov"


def cache_dir() -> Path:
    return paths.data_dir() / "openvino" / "cache"


def _npu_present() -> bool:
    try:
        import openvino

        return "NPU" in openvino.Core().available_devices
    except Exception:  # noqa: BLE001 — no OpenVINO, no driver, no device: all mean "not here"
        return False


def _pipeline_class():
    import openvino_genai

    return openvino_genai.WhisperPipeline


def _decode(path: str):
    from faster_whisper.audio import decode_audio

    return decode_audio(path, sampling_rate=SAMPLE_RATE)


def _speech_spans(audio, options: dict) -> list[tuple[int, int]]:
    """Where someone speaks, as sample ranges — faster-whisper's own VAD, the one the CPU path uses."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    return [(span["start"], span["end"]) for span in get_speech_timestamps(audio, VadOptions(**options))]


def usable(name: str) -> bool:
    """An NPU, OpenVINO and the exported model are all here."""
    return model_dir(name).is_dir() and _npu_present()


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list | None = None


@dataclass
class Info:
    duration: float


class NpuWhisper:
    """faster-whisper's `transcribe`, answered by OpenVINO on the NPU."""

    def __init__(self, name: str):
        cache_dir().mkdir(parents=True, exist_ok=True)
        self._pipeline = _pipeline_class()(str(model_dir(name)), "NPU", CACHE_DIR=str(cache_dir()))
        self._lock = threading.Lock()  # one NPU, one inference at a time

    def transcribe(self, audio, language: str = "de", vad_filter: bool = True, vad_parameters: dict | None = None,
                   hotwords: str | None = None, **_ignored):
        """(segments, info) like faster-whisper. Word times and hints are not for the NPU; the hotwords are applied
        afterwards instead, as a correction towards the user's own words (vocab_fix, E75)."""
        from guppi.services import vocab_fix

        samples = _decode(audio) if isinstance(audio, str) else audio
        duration = len(samples) / SAMPLE_RATE
        spans = _speech_spans(samples, vad_parameters or {}) if vad_filter else [(0, len(samples))]
        vocabulary = vocab_fix.vocabulary_of(hotwords)
        segments = self._segments(samples, spans, language)
        if vocabulary:
            segments = (Segment(s.start, s.end, vocab_fix.fix(s.text, vocabulary), s.words) for s in segments)
        return segments, Info(duration=duration)

    def _segments(self, samples, spans, language: str):
        for start, end in spans:
            offset = start / SAMPLE_RATE
            with self._lock:
                result = self._pipeline.generate(
                    samples[start:end].tolist(), language=f"<|{language}|>", task="transcribe",
                    return_timestamps=True,
                )
            chunks = getattr(result, "chunks", None) or []
            if chunks:
                for chunk in chunks:
                    text = chunk.text.strip()
                    if text:
                        yield Segment(offset + chunk.start_ts, offset + chunk.end_ts, text)
            else:
                text = " ".join(t.strip() for t in getattr(result, "texts", []) if t.strip())
                if text:
                    yield Segment(offset, end / SAMPLE_RATE, text)


def _compile(name: str) -> None:
    try:
        model = NpuWhisper(name)
    except Exception:  # noqa: BLE001 — a broken driver must leave the CPU in charge, not break dictation
        log.exception("whisper on the NPU could not be prepared — staying on the CPU")
        with _lock:
            _failed.add(name)
            _compiling.pop(name, None)
        return
    with _lock:
        _ready[name] = model
        _compiling.pop(name, None)
    log.info("whisper %s ready on the NPU", name)


def ready_model(name: str) -> NpuWhisper | None:
    """The NPU model when it is compiled; otherwise start compiling it in the background (once) and say None."""
    with _lock:
        if name in _ready:
            return _ready[name]
        if name in _failed or name in _compiling:
            return None
    if not usable(name):
        return None
    with _lock:
        if name not in _compiling and name not in _ready:
            log.info("whisper %s: preparing the NPU in the background (the first time takes minutes)", name)
            thread = threading.Thread(target=_compile, args=(name,), daemon=True, name=f"whisper-npu-{name}")
            _compiling[name] = thread
            thread.start()
    return None


def status(name: str) -> str:
    """For the settings: ready, compiling, failed, no_model or no_npu."""
    with _lock:
        if name in _ready:
            return "ready"
        if name in _compiling:
            return "compiling"
        if name in _failed:
            return "failed"
    if not _npu_present():
        return "no_npu"
    return "no_model" if not model_dir(name).is_dir() else "idle"


def compiling() -> bool:
    with _lock:
        return bool(_compiling)


def wait_until_ready(timeout: float) -> None:
    with _lock:
        threads = list(_compiling.values())
    for thread in threads:
        thread.join(timeout)


def forget() -> None:
    """Drop what is loaded (tests; a changed model setting)."""
    with _lock:
        _ready.clear()
        _failed.clear()
