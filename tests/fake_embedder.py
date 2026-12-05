"""A deterministic stand-in for the embedding model: hashed bag of word stems."""

from __future__ import annotations

import re
import zlib

import numpy as np


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += len(texts)
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, text in enumerate(texts):
            for word in re.findall(r"[a-zäöüß0-9]+", text.lower().split("query:")[-1]):
                out[i, zlib.crc32(word[:5].encode()) % 64] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return out / norms
