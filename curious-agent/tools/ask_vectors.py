"""E130: would a vector search find the entry an Ask question is about more often than the keywords do?

Runs on the scratch dir of `ask_recall.py` (its DB copy, its questions written by colibri, and its
results.json for the keyword path), so all methods answer the same questions:

- keywords: what `ask_recall.py` recorded (ask_query → agenda.search → the data block);
- BM25: `ask_recall.lexical`'s ranking, top k;
- vectors: every active entry embedded through the local Ollama (`qwen3-embedding:0.6b` by default),
  long notes in chunks; an entry scores with its best chunk; questions get the model's query instruction;
- hybrid: reciprocal rank fusion of BM25 and vectors.

Privacy: everything stays on this machine (Ollama on 127.0.0.1); embeddings and per-question results stay in
the scratch dir; only counts are printed.

Usage: .venv/bin/python curious-agent/tools/ask_vectors.py <ask_recall scratch dir> [--model qwen3-embedding:0.6b]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ask_recall  # noqa: E402 — the BM25 of E83, so both benches rank the same way

OLLAMA = "http://127.0.0.1:11434/api/embed"
CHUNK = 1200  # characters per chunk of a long note
OVERLAP = 200
INSTRUCT = "Instruct: Given a question a person asks their personal organizer, retrieve the entry that answers it\nQuery: "
KS = (5, 10, 20)


def embed(texts: list[str], model: str, batch: int = 32) -> np.ndarray:
    out = []
    for start in range(0, len(texts), batch):
        body = json.dumps({"model": model, "input": texts[start:start + batch]}).encode()
        request = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=600) as response:
            out.extend(json.load(response)["embeddings"])
    vectors = np.asarray(out, dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def _sections(notes: str) -> list[tuple[str, str]]:
    """(heading, paragraph) pairs: markdown headings set the heading, blank lines end a paragraph."""
    heading, out, paragraph = "", [], []
    for line in notes.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if paragraph:
                out.append((heading, " ".join(paragraph)))
                paragraph = []
            heading = stripped.lstrip("#").strip()
        elif not stripped:
            if paragraph:
                out.append((heading, " ".join(paragraph)))
                paragraph = []
        else:
            paragraph.append(stripped)
    if paragraph:
        out.append((heading, " ".join(paragraph)))
    return out


def structured(head: str, notes: str) -> list[str]:
    """Paragraphs packed up to CHUNK characters within one heading; the heading goes into every chunk,
    so a passage keeps what it is about. A paragraph longer than CHUNK is cut like the fixed way."""
    texts, current, current_heading = [], [], None
    for heading, paragraph in _sections(notes):
        pieces = [paragraph[i:i + CHUNK] for i in range(0, len(paragraph), CHUNK - OVERLAP)] or [""]
        for piece in pieces:
            size = sum(len(x) for x in current)
            if current and (heading != current_heading or size + len(piece) > CHUNK):
                texts.append(f"{head}\n{current_heading or ''}\n" + "\n".join(current))
                current = []
            current_heading = heading
            current.append(piece)
    if current:
        texts.append(f"{head}\n{current_heading or ''}\n" + "\n".join(current))
    return texts or [head]


def chunks(db: Path, mode: str = "fixed") -> tuple[list[int], list[str]]:
    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select id, type, title, coalesce(notes,''), coalesce(category,''), coalesce(tags,''), "
        "external_source, coalesce(due_at,'') from items where archived_at is null"
    ).fetchall()
    owners, texts = [], []
    for item_id, kind, title, notes, category, tags, external, due in rows:
        head = f"{title} ({kind}; {category}; {tags})"
        if mode == "structured":
            if external:  # a mirror: its notes are the invitation text every mirror shares
                owners.append(item_id)
                texts.append(f"{head} {due[:16]}")
                continue
            for text in structured(head, notes):
                owners.append(item_id)
                texts.append(text)
            continue
        flat = " ".join(notes.split())
        if len(flat) <= CHUNK:
            owners.append(item_id)
            texts.append(f"{head}\n{flat}")
            continue
        for start in range(0, len(flat), CHUNK - OVERLAP):
            owners.append(item_id)
            texts.append(f"{head}\n{flat[start:start + CHUNK]}")
    return owners, texts


def rank_by_vectors(query: np.ndarray, owners: list[int], vectors: np.ndarray) -> list[int]:
    scores = vectors @ query
    best: dict[int, float] = {}
    for owner, score in zip(owners, scores):
        if score > best.get(owner, -2.0):
            best[owner] = float(score)
    return sorted(best, key=best.get, reverse=True)


def rank_by_bm25(db: Path, question: str) -> list[int]:
    return ask_recall.bm25_ranking(db, question)


def fused(*rankings: list[int], k: int = 60) -> list[int]:
    score: dict[int, float] = {}
    for ranking in rankings:
        for rank, item_id in enumerate(ranking[:200]):
            score[item_id] = score.get(item_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(score, key=score.get, reverse=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--model", default="qwen3-embedding:0.6b")
    parser.add_argument("--engine", choices=("ollama", "onnx"), default="ollama")
    parser.add_argument("--chunking", choices=("fixed", "structured"), default="fixed")
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    db = scratch / "guppi.db"
    asked = json.loads((scratch / "questions.json").read_text())
    keyword_runs = json.loads((scratch / "results.json").read_text())

    owners, texts = chunks(db, args.chunking)
    if args.engine == "onnx":
        from onnx_embed import OnnxEmbedder

        engine = OnnxEmbedder()
        encode = engine.embed
    else:
        def encode(batch):
            return embed(batch, args.model)
    name = args.model.replace(":", "_").replace("/", "_") if args.engine == "ollama" else "onnx-int8"
    cache = scratch / f"vectors-{name}-{args.chunking}.npz"
    old_cache = scratch / f"vectors-{name}.npz"  # E130's file, fixed chunking
    if args.chunking == "fixed" and old_cache.exists() and not cache.exists():
        old_cache.rename(cache)
    started = time.monotonic()
    if cache.exists():
        stored = np.load(cache)
        vectors, owners = stored["vectors"], list(stored["owners"])
    else:
        vectors = encode(texts)
        np.savez(cache, vectors=vectors, owners=np.asarray(owners))
        print(f"embedded {len(texts)} chunks of {len(set(owners))} entries in {time.monotonic() - started:.0f} s")

    for kind in ("natural", "paraphrased"):
        questions = [q for q in asked if q[kind]]
        query_vectors = encode([INSTRUCT + q[kind] for q in questions])
        keyword = {r["id"] for r in keyword_runs if r["kind"] == kind and r["found"] and not r["error"]}
        hits = {name: {k: 0 for k in KS} for name in ("bm25", "vectors", "hybrid")}
        for question, query in zip(questions, query_vectors):
            by_vectors = rank_by_vectors(query, owners, vectors)
            by_bm25 = rank_by_bm25(db, question[kind])
            for name, ranking in (("bm25", by_bm25), ("vectors", by_vectors), ("hybrid", fused(by_vectors, by_bm25))):
                for k in KS:
                    hits[name][k] += question["id"] in ranking[:k]
        print(f"{kind:12} keywords (data block) {len(keyword)}/{len(questions)}")
        for name, counts in hits.items():
            print(f"{'':12} {name:8} " + " · ".join(f"top{k} {counts[k]}/{len(questions)}" for k in KS))


if __name__ == "__main__":
    main()
