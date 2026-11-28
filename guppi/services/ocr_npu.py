"""Text recognition with the NPU — RapidOCR's own models, faster and nearly without CPU (E74).

Measured under load (colibri reading on the CPU), per run:

    detection, 1440×2560     onnxruntime CPU 907 ms, 16.3 s of CPU — OpenVINO CPU 296 ms, 2.8 s — NPU 191 ms
    recognition, 6 × 48×640  onnxruntime CPU 718 ms, 10.4 s of CPU — NPU 140 ms, 0.00 s of CPU

On the corpus of E51/E52 (`ocr_structure.py`, nine invented screens of 30 known lines): the NPU for both models found
268 of 270 lines — the detector at the NPU's FP16 merged two table cells into one box ("VerantwortlichFä!lig"). So:

* the **recognizer** runs on the NPU. The NPU compiles a model for one fixed input shape, and a batch of lines varies
  with every screenshot, so each batch is padded with zeros to a bucket — six lines, width in steps of 320 — and the
  output is cut back to the lines and the steps (one per eight pixels) it was given. Zeros are what RapidOCR itself
  pads a line with. A bucket compiles once (~9 s, then cached on disk with whisper's NPU cache) in the background;
  until it is ready, and if compiling fails, onnxruntime reads as before. Nobody waits.
* the **detector** runs on OpenVINO's CPU plugin at full precision: any shape, no padding of a 6240-pixel desktop,
  three times faster than onnxruntime with a sixth of the CPU time.

Together: all 270 lines like today, 2.6–3.1 s instead of 6.3–9.4 s for a full-HD screen, 6.8 s instead of 24 s for
4K, 11–12 s instead of 17–32 s for a 6240-pixel desktop.
"""

from __future__ import annotations

import logging
import math
import threading

import numpy as np

log = logging.getLogger(__name__)

DET_ROWS, DET_COLUMNS = 480, 640
REC_BATCH, REC_WIDTH = 6, 320


def det_bucket(n: int, channels: int, rows: int, columns: int) -> tuple:
    return (n, channels, math.ceil(rows / DET_ROWS) * DET_ROWS, math.ceil(columns / DET_COLUMNS) * DET_COLUMNS)


def rec_bucket(n: int, channels: int, rows: int, columns: int) -> tuple:
    return (max(n, REC_BATCH), channels, rows, math.ceil(columns / REC_WIDTH) * REC_WIDTH)


def npu_present() -> bool:
    from guppi.services import whisper_npu

    return whisper_npu._npu_present()


def _compile_shape(path: str, kind: str, shape: tuple):
    """The model compiled for the NPU at one shape, as a callable: array in, first output out."""
    import openvino as ov

    from guppi.services import whisper_npu

    core = ov.Core()
    cache = whisper_npu.cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    core.set_property({"CACHE_DIR": str(cache)})
    model = core.read_model(path)
    model.reshape({model.inputs[0].any_name: shape})
    compiled = core.compile_model(model, "NPU")
    request = compiled.create_infer_request()
    lock = threading.Lock()

    def run(x):
        with lock:
            return request.infer({0: x})[0].copy()

    return run


class StaticSession:
    """Stands where RapidOCR keeps its onnxruntime session: called with an array, answers [output]."""

    def __init__(self, path: str, kind: str, original):
        self._path, self._kind, self._original = path, kind, original
        self._compiled: dict[tuple, object] = {}
        self._compiling: dict[tuple, threading.Thread] = {}
        self._failed: set[tuple] = set()
        self._lock = threading.Lock()

    def __getattr__(self, name):
        # Everything RapidOCR asks besides running the model (the character list) stays with the original.
        return getattr(self._original, name)

    def __call__(self, x: np.ndarray):
        shape = (det_bucket if self._kind == "det" else rec_bucket)(*x.shape)
        model = self._ready(shape)
        if model is None:
            return self._original(x)
        padded = np.zeros(shape, dtype=np.float32)
        padded[tuple(slice(0, size) for size in x.shape)] = x
        out = model(padded)
        if self._kind == "det":
            return [out[:, :, : x.shape[2], : x.shape[3]]]
        steps = math.ceil(x.shape[3] * out.shape[1] / shape[3])
        return [out[: x.shape[0], :steps, :]]

    def _ready(self, shape: tuple):
        with self._lock:
            if shape in self._compiled:
                return self._compiled[shape]
            if shape in self._failed or shape in self._compiling:
                return None
            thread = threading.Thread(target=self._compile, args=(shape,), daemon=True, name=f"ocr-npu-{shape}")
            self._compiling[shape] = thread
        log.info("ocr %s: compiling %s for the NPU in the background", self._kind, shape)
        thread.start()
        return None

    def _compile(self, shape: tuple) -> None:
        try:
            model = _compile_shape(self._path, self._kind, shape)
        except Exception:  # noqa: BLE001 — the CPU session keeps reading
            log.exception("ocr %s: %s could not be compiled for the NPU — the CPU reads it", self._kind, shape)
            with self._lock:
                self._failed.add(shape)
                self._compiling.pop(shape, None)
            return
        with self._lock:
            self._compiled[shape] = model
            self._compiling.pop(shape, None)

    def wait(self, timeout: float) -> None:
        with self._lock:
            threads = list(self._compiling.values())
        for thread in threads:
            thread.join(timeout)


def _compile_cpu(path: str):
    """The model on OpenVINO's CPU plugin, any input shape, full precision."""
    import openvino as ov

    compiled = ov.Core().compile_model(path, "CPU")
    request = compiled.create_infer_request()
    lock = threading.Lock()

    def run(x):
        with lock:
            return request.infer({0: x})[0].copy()

    return run


class CpuSession:
    """The detector on OpenVINO's CPU: compiled once (about a second), then called like the onnxruntime session."""

    def __init__(self, path: str, original):
        self._path, self._original, self._model = path, original, None

    def __getattr__(self, name):
        return getattr(self._original, name)

    def __call__(self, x: np.ndarray):
        if self._model is None:
            try:
                self._model = _compile_cpu(self._path)
            except Exception:  # noqa: BLE001 — onnxruntime keeps reading
                log.exception("ocr det: OpenVINO on the CPU failed — onnxruntime reads")
                self._model = self._original
                return self._original(x)
        if self._model is self._original:
            return self._original(x)
        return [self._model(x)]

    def wait(self, timeout: float) -> None:
        pass


def install(engine, det_path: str, rec_path: str) -> bool:
    """Speed up a RapidOCR engine's two models; False (and nothing changed) without an NPU.

    The recognizer goes to the NPU. The detector stays on the CPU, but OpenVINO's: on the NPU (FP16) it merged two
    table cells into one box ("Verantwortlich" + "Fällig" → "VerantwortlichFä!lig", 268 of 270 lines found); on
    OpenVINO's CPU at full precision it reads all 270 like onnxruntime, three times faster and with a sixth of the
    CPU time, and without padding a 6240-pixel desktop to a fixed shape (E74).
    """
    if not npu_present():
        return False
    engine.text_detector.infer = CpuSession(det_path, engine.text_detector.infer)
    engine.text_recognizer.session = StaticSession(rec_path, "rec", engine.text_recognizer.session)
    return True
