"""Text recognition on the NPU (E74): the same ONNX models, padded to a few fixed shapes the NPU can compile.

No test touches the real NPU: compiling is replaced by a fake that answers with outputs shaped like the real models'
(the detector a probability map as large as its input, the recognizer one step per eight pixels of width).
"""

from __future__ import annotations

import threading

import numpy as np
import pytest

from guppi.services import ocr_npu


class FakeCompiled:
    """Answers like the compiled model for one fixed shape: det → (1,1,H,W), rec → (N, W/8, 97)."""

    def __init__(self, kind: str, shape: tuple):
        self.kind, self.shape, self.inputs = kind, shape, []

    def __call__(self, x):
        assert x.shape == self.shape, (x.shape, self.shape)  # the NPU only takes its compiled shape
        self.inputs.append(x)
        if self.kind == "det":
            return x[:, :1, :, :] + 1.0  # a map with the input's own size
        n, _, _, w = x.shape
        out = np.zeros((n, w // 8, 97), dtype=np.float32)
        out[:, :, 0] = np.arange(w // 8)  # step numbers, so a crop can be checked
        return out


@pytest.fixture
def npu(monkeypatch):
    compiled: dict[tuple, FakeCompiled] = {}

    def compile_shape(path, kind, shape):
        compiled[shape] = FakeCompiled(kind, shape)
        return compiled[shape]

    monkeypatch.setattr(ocr_npu, "_compile_shape", compile_shape)
    return compiled


def cpu_session(kind):
    calls = []

    def run(x):
        calls.append(x.shape)
        if kind == "det":
            return [np.full((1, 1) + x.shape[2:], 7.0, dtype=np.float32)]
        return [np.full((x.shape[0], x.shape[3] // 8, 97), 7.0, dtype=np.float32)]

    run.calls = calls
    run.marker = "original"
    return run


def test_shapes_round_up_to_a_few_buckets():
    assert ocr_npu.det_bucket(1, 3, 1088, 1920) == (1, 3, 1440, 1920)
    assert ocr_npu.det_bucket(1, 3, 1440, 2560) == (1, 3, 1440, 2560)
    assert ocr_npu.det_bucket(1, 3, 736, 6240) == (1, 3, 960, 6400)
    assert ocr_npu.rec_bucket(4, 3, 48, 500) == (6, 3, 48, 640)
    assert ocr_npu.rec_bucket(6, 3, 48, 320) == (6, 3, 48, 320)


def test_the_cpu_answers_while_a_shape_compiles_then_the_npu(npu):
    original = cpu_session("det")
    session = ocr_npu.StaticSession("det.onnx", "det", original)
    x = np.ones((1, 3, 1088, 1920), dtype=np.float32)

    first = session(x)[0]
    session.wait(5)
    second = session(x)[0]

    assert first[0, 0, 0, 0] == 7.0  # the CPU's answer, while the NPU compiled
    assert second.shape == (1, 1, 1088, 1920)  # padded to 1440 rows on the NPU, cut back after
    assert second[0, 0, 0, 0] == 2.0
    padded = npu[(1, 3, 1440, 1920)].inputs[0]
    assert padded[0, 0, 1087, 0] == 1.0 and padded[0, 0, 1088, 0] == 0.0  # zeros below the image


def test_the_recognizer_gets_its_own_rows_and_steps_back(npu):
    session = ocr_npu.StaticSession("rec.onnx", "rec", cpu_session("rec"))
    x = np.ones((4, 3, 48, 500), dtype=np.float32)

    session(x)
    session.wait(5)
    out = session(x)[0]

    assert out.shape == (4, 63, 97)  # 4 lines, ceil(500/8) steps — the padded batch rows and steps are gone
    assert list(out[0, :3, 0]) == [0.0, 1.0, 2.0]


def test_one_compile_per_shape_however_often_it_is_asked(npu, monkeypatch):
    started = []
    release = threading.Event()
    real = ocr_npu._compile_shape

    def slow(path, kind, shape):
        started.append(shape)
        release.wait(5)
        return real(path, kind, shape)

    monkeypatch.setattr(ocr_npu, "_compile_shape", slow)
    session = ocr_npu.StaticSession("det.onnx", "det", cpu_session("det"))
    x = np.ones((1, 3, 1088, 1920), dtype=np.float32)

    for _ in range(3):
        session(x)
    release.set()
    session.wait(5)

    assert started == [(1, 3, 1440, 1920)]


def test_a_failed_compile_leaves_the_cpu_in_charge(monkeypatch):
    def broken(path, kind, shape):
        raise RuntimeError("no npu")

    monkeypatch.setattr(ocr_npu, "_compile_shape", broken)
    original = cpu_session("det")
    session = ocr_npu.StaticSession("det.onnx", "det", original)
    x = np.ones((1, 3, 480, 640), dtype=np.float32)

    session(x)
    session.wait(5)
    session(x)

    assert len(original.calls) == 2


def test_everything_else_is_asked_of_the_original_session():
    original = cpu_session("rec")
    session = ocr_npu.StaticSession("rec.onnx", "rec", original)

    assert session.marker == "original"


def test_installing_puts_the_detector_on_openvino_cpu_and_the_recognizer_on_the_npu(monkeypatch):
    """The detector on the NPU (FP16) merged two table cells ("VerantwortlichFä!lig", E74); on OpenVINO's CPU at
    full precision it reads like today, three times faster. The recognizer on the NPU lost nothing."""
    monkeypatch.setattr(ocr_npu, "npu_present", lambda: True)
    monkeypatch.setattr(ocr_npu, "_compile_cpu", lambda path: (lambda x: np.zeros((1, 1) + x.shape[2:])))
    engine = type("Engine", (), {})()
    engine.text_detector = type("Det", (), {"infer": cpu_session("det")})()
    engine.text_recognizer = type("Rec", (), {"session": cpu_session("rec")})()

    assert ocr_npu.install(engine, "det.onnx", "rec.onnx") is True
    assert isinstance(engine.text_detector.infer, ocr_npu.CpuSession)
    assert isinstance(engine.text_recognizer.session, ocr_npu.StaticSession)
    out = engine.text_detector.infer(np.ones((1, 3, 1088, 1920), dtype=np.float32))[0]
    assert out.shape == (1, 1, 1088, 1920)  # any shape, no padding


def test_installing_without_an_npu_changes_nothing(monkeypatch):
    monkeypatch.setattr(ocr_npu, "npu_present", lambda: False)
    engine = type("Engine", (), {})()
    engine.text_detector = type("Det", (), {"infer": "det-session"})()
    engine.text_recognizer = type("Rec", (), {"session": "rec-session"})()

    assert ocr_npu.install(engine, "det.onnx", "rec.onnx") is False
    assert engine.text_detector.infer == "det-session" and engine.text_recognizer.session == "rec-session"
