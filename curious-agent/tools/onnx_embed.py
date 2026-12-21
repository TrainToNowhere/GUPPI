"""Qwen3-Embedding-0.6B through onnxruntime, without a server (E130/E131).

The onnx-community export is a decoder with a KV cache: an empty past is handed in, the
vector is the last real token's hidden state (the model's own pooling), L2-normalised.
Used by ask_vectors.py (`--engine onnx`); the app's version will live in guppi/services.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

MODEL_DIR = Path.home() / ".local/share/GUPPI/embedding/qwen3-embedding-0.6b-onnx"
MAX_TOKENS = 1024


class OnnxEmbedder:
    def __init__(self, model_dir: Path = MODEL_DIR, threads: int = 0):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(model_dir / "onnx" / "model_int8.onnx"), options,
                                            providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.eos = self.tokenizer.token_to_id("<|endoftext|>")
        self.past = [i for i in self.session.get_inputs() if i.name.startswith("past_key_values")]

    def _ids(self, text: str) -> list[int]:
        ids = self.tokenizer.encode(text, add_special_tokens=False).ids[: MAX_TOKENS - 1]
        return ids + [self.eos]  # the model pools on the end-of-text token

    def embed(self, texts: list[str], batch: int = 8) -> np.ndarray:
        out = []
        for start in range(0, len(texts), batch):
            rows = [self._ids(t) for t in texts[start:start + batch]]
            width = max(len(r) for r in rows)
            ids = np.zeros((len(rows), width), dtype=np.int64)
            mask = np.zeros((len(rows), width), dtype=np.int64)
            for i, r in enumerate(rows):  # left padding: the last column is every row's last token
                ids[i, width - len(r):] = r
                mask[i, width - len(r):] = 1
            positions = np.clip(np.cumsum(mask, axis=1) - 1, 0, None)
            feed = {"input_ids": ids, "attention_mask": mask, "position_ids": positions}
            for p in self.past:
                feed[p.name] = np.zeros((len(rows), 8, 0, 128), dtype=np.float32)
            hidden = self.session.run(["last_hidden_state"], feed)[0]
            out.append(hidden[:, -1, :])
        vectors = np.concatenate(out).astype(np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
