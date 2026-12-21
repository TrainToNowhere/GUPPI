"""Speech recognition on the NPU (E73): the same interface as faster-whisper, chosen when the NPU is there.

No test touches a real NPU: OpenVINO's pipeline and the voice-activity detection are replaced by fakes. What is
tested is the contract the rest of voice.py relies on — segments with start, end and text, in recording time — and
the choice between the engines, which must never make a dictation wait for the NPU's first compile.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import numpy as np
import pytest

from guppi.services import settings, voice, whisper_npu


class FakePipeline:
    """What openvino_genai.WhisperPipeline answers: one result per call, chunks in seconds of the piece it got."""

    def __init__(self, model_dir, device, **properties):
        self.model_dir, self.device, self.properties = model_dir, device, properties
        self.calls: list[dict] = []

    def generate(self, samples, **config):
        self.calls.append(dict(config, seconds=len(samples) / 16000))
        number = len(self.calls)
        return SimpleNamespace(
            chunks=[SimpleNamespace(start_ts=0.2, end_ts=1.0, text=f" Satz {number}.")],
            texts=[f" Satz {number}."],
        )


@pytest.fixture
def npu(monkeypatch, tmp_path):
    """An NPU with the model in place; speech at 1–2 s and 5–7 s of every recording."""
    model = tmp_path / "whisper-large-v3-turbo-int8-ov"
    model.mkdir()
    monkeypatch.setattr(whisper_npu, "model_dir", lambda name: tmp_path / f"whisper-{name}-int8-ov")
    monkeypatch.setattr(whisper_npu, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr(whisper_npu, "_npu_present", lambda: True)
    monkeypatch.setattr(whisper_npu, "_pipeline_class", lambda: FakePipeline)
    monkeypatch.setattr(whisper_npu, "_speech_spans", lambda audio, options: [(16000, 32000), (80000, 112000)])
    whisper_npu.forget()
    yield model
    whisper_npu.forget()


def test_segments_are_in_recording_time_and_carry_the_text(npu):
    model = whisper_npu.NpuWhisper("large-v3-turbo")
    audio = np.zeros(10 * 16000, dtype=np.float32)

    segments, info = model.transcribe(audio, language="de", vad_filter=True, word_timestamps=True,
                                      hotwords="Flyer Druckfreigabe", condition_on_previous_text=False,
                                      vad_parameters={"min_silence_duration_ms": 500})
    segments = list(segments)

    assert [(round(s.start, 2), round(s.end, 2), s.text) for s in segments] == [
        (1.2, 2.0, "Satz 1."), (5.2, 6.0, "Satz 2."),
    ]
    assert info.duration == pytest.approx(10.0)
    assert all(s.words is None for s in segments)  # word times fail on the NPU: the segment start stands in


def test_the_npu_gets_the_language_and_no_hint_it_cannot_take(npu):
    model = whisper_npu.NpuWhisper("large-v3-turbo")

    list(model.transcribe(np.zeros(16000 * 10, dtype=np.float32), language="de", hotwords="Flyer")[0])

    call = model._pipeline.calls[0]
    assert call["language"] == "<|de|>" and call["task"] == "transcribe" and call["return_timestamps"] is True
    assert "hotwords" not in call and "initial_prompt" not in call  # both fail on the NPU's static shapes (E73)
    assert model._pipeline.device == "NPU"
    assert "CACHE_DIR" in model._pipeline.properties  # the five-minute compile happens once, not per start


def test_a_file_is_decoded_before_it_is_heard(npu, monkeypatch):
    monkeypatch.setattr(whisper_npu, "_decode", lambda path: np.zeros(16000 * 8, dtype=np.float32))
    model = whisper_npu.NpuWhisper("large-v3-turbo")

    segments, info = model.transcribe("/tmp/dictation.webm", language="de")

    assert len(list(segments)) == 2 and info.duration == pytest.approx(8.0)


def test_without_an_npu_or_its_model_the_npu_is_not_ready(npu, monkeypatch, tmp_path):
    assert whisper_npu.usable("large-v3-turbo")
    assert not whisper_npu.usable("medium")  # no model downloaded for it
    monkeypatch.setattr(whisper_npu, "_npu_present", lambda: False)
    assert not whisper_npu.usable("large-v3-turbo")


# --- the choice in voice.py ---------------------------------------------------------------


@pytest.fixture
def engines(monkeypatch):
    built: list[str] = []
    monkeypatch.setattr(voice.VoiceCapture, "_load_model", staticmethod(lambda name: built.append(name) or "cpu-model"))
    voice._model_cache.clear()
    yield built
    voice._model_cache.clear()


def test_the_cpu_answers_while_the_npu_compiles_the_first_time(npu, engines, monkeypatch):
    started = threading.Event()
    release = threading.Event()

    class SlowPipeline(FakePipeline):
        def __init__(self, *args, **kwargs):
            started.set()
            release.wait(5)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(whisper_npu, "_pipeline_class", lambda: SlowPipeline)

    first = voice.VoiceCapture()._model()

    assert first == "cpu-model"  # nobody waits five minutes for a dictation
    assert started.wait(5)  # the compile runs in the background
    release.set()
    with whisper_npu._lock:
        compiling = list(whisper_npu._compiling.values())
    for thread in compiling:
        thread.join(5)
    assert isinstance(voice.VoiceCapture()._model(), whisper_npu.NpuWhisper)


def test_cpu_in_the_settings_keeps_whisper_on_the_cpu(npu, engines):
    settings.set("whisper_device", "cpu")

    assert voice.VoiceCapture()._model() == "cpu-model"
    assert not whisper_npu.compiling()


def test_without_an_npu_automatic_means_the_cpu(npu, engines, monkeypatch):
    monkeypatch.setattr(whisper_npu, "_npu_present", lambda: False)

    assert voice.VoiceCapture()._model() == "cpu-model"
    assert not whisper_npu.compiling()
