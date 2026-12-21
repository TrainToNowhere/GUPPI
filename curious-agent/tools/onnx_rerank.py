"""Qwen3-Reranker-0.6B (q4 ONNX in the data folder) through onnxruntime, no server (E137).

The reranker is a language model judging "does this document answer the query?": the score is
P("yes") against P("no") at the last position, in the model's own prompt format.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

MODEL_DIR = Path.home() / ".local/share/GUPPI/embedding/qwen3-reranker-0.6b-onnx"
INSTRUCTION = "Given a question a person asks their personal organizer, does this entry answer it?"
PREFIX = ("<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct "
          "provided. Note that the answer can only be \"yes\" or \"no\".<|im_end|>\n<|im_start|>user\n")
SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
MAX_DOC_TOKENS = 400


class OnnxReranker:
    def __init__(self, model_dir: Path = MODEL_DIR):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        self.session = ort.InferenceSession(str(model_dir / "onnx" / "model_q4.onnx"), options,
                                            providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.yes = self.tokenizer.token_to_id("yes")
        self.no = self.tokenizer.token_to_id("no")
        self.past = [i for i in self.session.get_inputs() if i.name.startswith("past_key_values")]

    def score(self, query: str, documents: list[str]) -> list[float]:
        out = []
        head = self.tokenizer.encode(PREFIX + f"<Instruct>: {INSTRUCTION}\n<Query>: {query}\n<Document>: ",
                                     add_special_tokens=False).ids
        tail = self.tokenizer.encode(SUFFIX, add_special_tokens=False).ids
        for document in documents:  # one at a time: the logits of every position over the whole vocabulary are big
            body = self.tokenizer.encode(document, add_special_tokens=False).ids[:MAX_DOC_TOKENS]
            ids = np.asarray([head + body + tail], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": np.ones_like(ids),
                    "position_ids": np.arange(ids.shape[1], dtype=np.int64)[None, :]}
            for past in self.past:
                feed[past.name] = np.zeros((1, past.shape[1], 0, past.shape[3]), dtype=np.float32)
            logits = self.session.run(["logits"], feed)[0][0, -1]
            pair = np.asarray([logits[self.no], logits[self.yes]], dtype=np.float64)
            pair = np.exp(pair - pair.max())
            out.append(float(pair[1] / pair.sum()))
        return out
