"""Text embeddings inside GUPPI — no server, no Ollama (journal E131–E133).

Qwen3-Embedding-0.6B as an int8 ONNX export runs through onnxruntime, which the
app already carries for the OCR. Measured on the user's data (E132): with BM25
it finds the entry an Ask question is about in 84 of 120 questions, colibri's
keywords alone in 58.

The export is a decoder with a KV cache: an empty past goes in, and the vector
is the hidden state of the end-of-text token (the model's own pooling),
L2-normalised. A question gets the model's instruction prefix, a document none.
The model is fetched by `make embedding`; without it, `get()` is None and every
caller keeps its old way.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np

from guppi import paths

log = logging.getLogger(__name__)

MODEL_NAME = "qwen3-embedding-0.6b-onnx"
REPO = "onnx-community/Qwen3-Embedding-0.6B-ONNX"
WEIGHTS = "onnx/model_int8.onnx"
MAX_TOKENS = 1024
DIMENSIONS = 1024
QUERY_PREFIX = (
    "Instruct: Given a question a person asks their personal organizer, retrieve the entry that answers it\nQuery: "
)

_lock = threading.Lock()
_engine: "Embedder | None" = None


def model_dir() -> Path:
    return paths.data_dir() / "embedding" / MODEL_NAME


def available() -> bool:
    return (model_dir() / WEIGHTS).exists() and (model_dir() / "tokenizer.json").exists()


def get() -> "Embedder | None":
    """The one engine of this process, loaded on first use; None without the model.

    On the phone the engine is the cloud's (llm/cloud_media.py), and only with an API key (task 1636).
    """
    global _engine
    from guppi import device

    if device.on_android():
        return _cloud()
    with _lock:
        if _engine is None and available():
            try:
                _engine = Embedder(model_dir())
            except Exception:  # noqa: BLE001 — a broken model file must not break a capture
                log.warning("embedding model could not be loaded", exc_info=True)
                return None
        return _engine


def _cloud():
    from guppi.llm.cloud_media import CloudEmbedder
    from guppi.services import settings

    if not (settings.get("openrouter_api_key") or "").strip():
        return None
    return CloudEmbedder()


SINCE_KEY = "embedding_cloud_since"


def since():
    """The first moment whose entries may be embedded, or None for all of them.

    The desktop embeds on this machine, so all. The phone sends passages to the cloud, and only of entries made after
    the cloud embedder first ran: "es dürfen NUR NEUE einträge an das modell" (the user, 2026-12-04). The moment is
    stored the first time it is asked for, so it does not move on with every start.
    """
    from datetime import datetime

    from guppi import device
    from guppi.services import settings

    if not device.on_android():
        return None
    stored = (settings.get(SINCE_KEY) or "").strip()
    try:
        return datetime.fromisoformat(stored)
    except ValueError:
        now = datetime.now().replace(microsecond=0)
        settings.set(SINCE_KEY, now.isoformat())
        log.info("cloud embeddings begin with the entries made from %s on", now.isoformat())
        return now


def reset() -> None:
    """Forget the loaded engine (tests, or a model that was just downloaded)."""
    global _engine
    with _lock:
        _engine = None


class Embedder:
    name = MODEL_NAME  # the vector index notes which model built it (services/vector_index.py)

    def __init__(self, directory: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        import os

        options = ort.SessionOptions()
        # Half the cores: the first build of the index runs for minutes next to the app (E133).
        options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        self.session = ort.InferenceSession(str(directory / WEIGHTS), options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.end = self.tokenizer.token_to_id("<|endoftext|>")
        self.past = [i for i in self.session.get_inputs() if i.name.startswith("past_key_values")]

    def _ids(self, text: str) -> list[int]:
        ids = self.tokenizer.encode(text, add_special_tokens=False).ids[: MAX_TOKENS - 1]
        return ids + [self.end]  # pooled on the end-of-text token; without it the vectors are worse (E131)

    def embed(self, texts: list[str], batch: int = 8) -> np.ndarray:
        if not texts:
            return np.zeros((0, DIMENSIONS), dtype=np.float32)
        out = []
        for start in range(0, len(texts), batch):
            rows = [self._ids(text) for text in texts[start:start + batch]]
            width = max(len(row) for row in rows)
            ids = np.zeros((len(rows), width), dtype=np.int64)
            mask = np.zeros((len(rows), width), dtype=np.int64)
            for i, row in enumerate(rows):  # left padding: the last column is every row's end token
                ids[i, width - len(row):] = row
                mask[i, width - len(row):] = 1
            feed = {"input_ids": ids, "attention_mask": mask,
                    "position_ids": np.clip(np.cumsum(mask, axis=1) - 1, 0, None)}
            for past in self.past:
                feed[past.name] = np.zeros((len(rows), past.shape[1], 0, past.shape[3]), dtype=np.float32)
            out.append(self.session.run(["last_hidden_state"], feed)[0][:, -1, :])
        vectors = np.concatenate(out).astype(np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
