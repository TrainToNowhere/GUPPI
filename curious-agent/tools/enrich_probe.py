"""E161: do small per-entry metadata (a short summary, questions the entry answers) help the search?

The user's question (2026-12-03): is the Ask work on the right track, or do the entries need better data? Pilot,
asked for by the user with two limits: the metadata stay narrow, and the whole run takes at most half an hour.

On a COPY of the database (the scratch dir of an ask_recall run: guppi.db + questions.json, 40 entries with a
natural and a paraphrased question each), colibri writes for each of those entries a summary of at most two
sentences and three short questions the entry answers ("doc2query"). Enrichment stops at a deadline; the corpus is
the entries enriched by then, so every arm searches the same entries. Then each question is embedded and every
entry scored by its best vector, in arms:

  raw        the passages of the entry, as the vector index has them today
  +summary   raw plus the summary
  +questions raw plus the three questions
  +both      raw plus summary and questions
  meta only  summary and questions, no passages (the narrowest index)

Reported per arm and question kind: hit@1, hit@3 and the mean reciprocal rank of the entry the question was
written from. Bias to keep in mind: the test questions and the doc2query questions are written by the same model
from the same entry, which favours the question arms.

Privacy: everything the model writes stays in the scratch dir (enrich.json); only counts are printed.

Usage: .venv/bin/python curious-agent/tools/enrich_probe.py <scratch-dir> [--minutes 20]
       (rerunnable: enrich.json is reused and extended)
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

SUMMARY_CHARS = 240
QUESTION_CHARS = 100
QUESTIONS = 3
NOTES_SEEN = 4000  # characters of the entry the model reads; a long note's head carries most of it

PROMPT = """You index one entry of a personal organizer so that it can be found again later.
Write, in the language of the entry:
- summary: what the entry is about, at most two short sentences. Only what the entry says, nothing added.
- questions: exactly three short questions its owner might ask later that this entry answers. Use other words than
  the title where you can.
Return JSON only."""


def enrich(scratch: Path, ids: list[int], deadline: float) -> dict[str, dict]:
    from pydantic import BaseModel

    from guppi.llm import colibri
    from guppi.services import items as items_service
    from guppi.services import settings

    class Meta(BaseModel):
        summary: str
        questions: list[str]

    path = scratch / "enrich.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    model = settings.get("model_standard") or colibri.served_model()
    if not colibri.is_colibri(model):
        sys.exit(f"the standard model in the copy is not a colibri model: {model}")
    engine = colibri.client()
    seconds: list[float] = []
    for item_id in ids:
        if str(item_id) in out:
            continue
        if time.monotonic() > deadline:
            print(f"deadline: {len(out)} of {len(ids)} enriched", flush=True)
            break
        item = items_service.get(item_id)
        if item is None:
            continue
        text = f"Type: {item.type.value}\nTitle: {item.title}\nNotes: {(item.notes or '-')[:NOTES_SEEN]}"
        started = time.monotonic()
        try:
            meta = engine.structured("enrich_probe", PROMPT, text, Meta, model)
        except Exception as error:  # noqa: BLE001 — a lost card costs one entry, not the run
            print(f"entry failed: {type(error).__name__}", flush=True)
            continue
        seconds.append(time.monotonic() - started)
        out[str(item_id)] = {
            "summary": meta.summary.strip()[:SUMMARY_CHARS],
            "questions": [q.strip()[:QUESTION_CHARS] for q in meta.questions if q.strip()][:QUESTIONS],
        }
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
        print(f"enriched {len(out)}/{len(ids)} ({seconds[-1]:.0f} s)", flush=True)
    if seconds:
        print(f"seconds per entry: median {statistics.median(seconds):.0f}, max {max(seconds):.0f}")
    return out


def evaluate(asked: list[dict], meta: dict[str, dict]) -> None:
    import numpy as np

    from guppi.services import chunking, embeddings
    from guppi.services import items as items_service

    engine = embeddings.get()
    if engine is None:
        sys.exit("no embedding model")
    corpus = [int(item_id) for item_id in meta]
    texts: dict[str, dict[int, list[str]]] = {"raw": {}, "summary": {}, "questions": {}}
    for item_id in corpus:
        item = items_service.get(item_id)
        texts["raw"][item_id] = chunking.chunks(item)
        texts["summary"][item_id] = [meta[str(item_id)]["summary"]] if meta[str(item_id)]["summary"] else []
        texts["questions"][item_id] = meta[str(item_id)]["questions"]
    vectors: dict[str, dict[int, np.ndarray]] = {}
    for kind, by_item in texts.items():
        vectors[kind] = {}
        for item_id, parts in by_item.items():
            vectors[kind][item_id] = engine.embed(parts) if parts else np.zeros((0, 0), dtype=np.float32)
    arms = {
        "raw": ("raw",),
        "+summary": ("raw", "summary"),
        "+questions": ("raw", "questions"),
        "+both": ("raw", "summary", "questions"),
        "meta only": ("summary", "questions"),
    }
    sizes = [len(m["summary"]) + sum(len(q) for q in m["questions"]) for m in meta.values()]
    print(f"corpus {len(corpus)} entries · metadata chars per entry median {statistics.median(sizes):.0f} "
          f"max {max(sizes)}")
    in_corpus = [q for q in asked if q["id"] in set(corpus)]
    for kind in ("natural", "paraphrased"):
        questions = [q for q in in_corpus if q.get(kind)]
        query = engine.embed([embeddings.QUERY_PREFIX + q[kind] for q in questions])
        for arm, parts in arms.items():
            ranks = []
            for row, question in zip(query, questions):
                scores = {}
                for item_id in corpus:
                    stack = [vectors[part][item_id] for part in parts if vectors[part][item_id].size]
                    scores[item_id] = float(max((np.vstack(stack) @ row).max(), -1.0)) if stack else -1.0
                order = sorted(corpus, key=scores.get, reverse=True)
                ranks.append(order.index(question["id"]) + 1)
            hit1 = sum(rank == 1 for rank in ranks)
            hit3 = sum(rank <= 3 for rank in ranks)
            mrr = statistics.mean(1 / rank for rank in ranks)
            print(f"{kind:<12} {arm:<11} hit@1 {hit1:>2}/{len(ranks)} · hit@3 {hit3:>2}/{len(ranks)} · MRR {mrr:.2f}")


def main() -> None:
    scratch = Path(sys.argv[1]).expanduser().resolve()
    minutes = float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 20.0
    os.environ["GUPPI_DATA_DIR"] = str(scratch)
    from guppi.db.engine import init_db

    init_db()
    asked = json.loads((scratch / "questions.json").read_text())
    meta = enrich(scratch, [q["id"] for q in asked], time.monotonic() + minutes * 60)
    if len(meta) < 5:
        sys.exit("too few entries enriched to compare")
    evaluate(asked, meta)


if __name__ == "__main__":
    main()
