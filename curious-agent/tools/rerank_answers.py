"""E139: does a block of 10 reranked entries give better Ask answers than today's 20 fused ones?

E137 measured where the asked-about entry lands: the reranker puts it higher (top 10 69 -> 76 of 120), but with 30
candidates it pushes some below 20 (85 -> 81). Which serves the *answer* better is only answered by answers. Here:

- a COPY of the database (sqlite3 -readonly .backup), the live vector index copied next to it and refreshed, the
  embedding and reranker models linked read only;
- a random sample of entries with some text; colibri writes one question per entry whose short answer stands
  literally in the entry (kept only when it does);
- each question runs through the real `Pipeline.process_ask` twice: "fused" as built (retrieval.search, top 20),
  "reranked" with the search swapped for the reranker's top BLOCK of the fused top CANDIDATES.

Recorded: was the entry in the data block, does the answer contain the expected text, seconds. Questions, answers and
per-question results stay in the scratch dir; only counts are printed. Rerunnable: finished runs are kept.

Usage: .venv/bin/python curious-agent/tools/rerank_answers.py <scratch dir> [--n 20] [--seed 13]
       [--candidates 30] [--block 10] [--arms fused,reranked | fused,room]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
REAL_DIR = Path.home() / ".local/share/GUPPI"
REAL_DB = REAL_DIR / "guppi.db"
TEXT = 1600  # how much of an entry colibri sees when it writes the question
QUESTION_PROMPT = (
    "Hier ist ein Eintrag aus dem persönlichen Organizer einer Person.\n"
    "Schreibe eine kurze Frage auf Deutsch, die diese Person Wochen später an ihren Organizer stellen könnte, "
    "und deren Antwort genau in diesem Eintrag steht. Die Antwort muss kurz sein (ein Wort, eine Zahl, ein Name "
    "oder höchstens fünf Wörter) und wörtlich so im Eintrag vorkommen.\n"
    'Antworte nur mit JSON: {"question": "...", "answer": "..."}\n\n'
)
ARMS = ("fused", "reranked")
# E141: "room" runs as built but with every note's excerpt raised to a whole chunk (chunking.CHUNK), within the
# same budget — 44 % of the passages the index finds are longer than NOTES_EACH and were cut.
ROOM = 1200


def _flat(text: str) -> str:
    return " ".join((text or "").split())


def prepare(scratch: Path) -> None:
    """DB copy, index copy, model links — the real data dir is only read."""
    scratch.mkdir(parents=True, exist_ok=True)
    if not (scratch / "guppi.db").exists():
        subprocess.run(["sqlite3", "-readonly", str(REAL_DB), f".backup '{scratch / 'guppi.db'}'"], check=True)
        for name in ("vector_index.json", "vector_index.npz"):
            if (REAL_DIR / name).exists():
                shutil.copy2(REAL_DIR / name, scratch / name)
    if not (scratch / "embedding").exists():
        (scratch / "embedding").symlink_to(REAL_DIR / "embedding")


def sample(db: Path, n: int, seed: int) -> list[dict]:
    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select id, title, coalesce(notes, '') from items where archived_at is null order by id"
    ).fetchall()
    texts = [(i, _flat(f"{title}\n{notes}")) for i, title, notes in rows]
    rich = [(i, t) for i, t in texts if len(t) >= 120]
    picked = random.Random(seed).sample(rich, min(n * 2, len(rich)))  # some questions get dropped
    return [{"id": i, "text": t[:TEXT]} for i, t in picked]


def questions(entries: list[dict], n: int, path: Path) -> list[dict]:
    out = json.loads(path.read_text()) if path.exists() else []
    tried = {q["id"] for q in out}
    from pydantic import BaseModel

    from guppi.llm import colibri
    from guppi.services import settings

    class Asked(BaseModel):
        question: str
        answer: str

    model = settings.get("model_standard") or colibri.served_model()  # as pipeline._model() does
    engine = colibri.client()
    for entry in entries:
        if sum(1 for q in out if q["kept"]) >= n:
            break
        if entry["id"] in tried:
            continue
        try:
            asked = engine.structured("bench_questions", QUESTION_PROMPT, entry["text"], Asked, model)
            answer = _flat(asked.answer)
            kept = bool(answer) and bool(asked.question.strip()) and answer.casefold() in entry["text"].casefold()
            out.append({"id": entry["id"], "question": asked.question, "answer": answer, "kept": kept})
        except Exception as failure:  # noqa: BLE001 — a measurement records failures
            out.append({"id": entry["id"], "question": "", "answer": "", "kept": False,
                        "error": type(failure).__name__})
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return [q for q in out if q["kept"]][:n]


ATTEMPTS = 3
ENGINE_WAIT_SECONDS = 600


def _engine_back() -> bool:
    """Wait until colibri answers again (a restart takes about a minute); False when it does not."""
    from guppi.llm import colibri

    deadline = time.monotonic() + ENGINE_WAIT_SECONDS
    time.sleep(5)
    while time.monotonic() < deadline:
        if colibri.served_model():
            return True
        time.sleep(5)
    return False


def answer_runs(asked: list[dict], path: Path, candidates: int, block: int, arms=ARMS) -> list[dict]:
    from onnx_rerank import OnnxReranker

    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import agenda, chunking, items as items_service, retrieval

    done = json.loads(path.read_text()) if path.exists() else []
    seen = {(r["id"], r["arm"]) for r in done}
    shown: list = []
    original_format, original_search = agenda.format_items, retrieval.search
    reranker = OnnxReranker() if "reranked" in arms else None  # 2+ GB: only when it runs (E139 OOM)
    rerank_seconds: list = []

    def spy_format(items, *args, **kwargs):
        shown[:] = [item.id for item in items]
        return original_format(items, *args, **kwargs)

    def reranked_search(text, limit=retrieval.LIMIT, embedder="default"):
        hits = original_search(text, limit=candidates, embedder=embedder)
        documents = []
        for hit in hits:  # the same text per candidate as rerank_bench.py (E137)
            if hit.passage:
                documents.append(hit.passage)
            else:
                item = items_service.get(hit.item_id)
                documents.append(f"{chunking.head(item)}\n{' '.join((item.notes or '').split())[:1200]}")
        started = time.monotonic()
        scores = reranker.score(text, documents)
        rerank_seconds[:] = [time.monotonic() - started]
        ranked = [hit for _, hit in sorted(zip(scores, hits), key=lambda pair: -pair[0])]
        return ranked[:block]

    agenda.format_items = spy_format
    # Since E155 the app gives a ranked list NOTES_RANKED per note; "fused" is the old 400, "room" a chunk.
    notes_ranked = agenda.NOTES_RANKED
    pipeline = Pipeline(default_client())
    for question in asked:
        for arm in arms:
            if (question["id"], arm) in seen:
                continue
            retrieval.search = reranked_search if arm == "reranked" else original_search
            agenda.NOTES_RANKED = ROOM if arm == "room" else agenda.NOTES_EACH
            shown.clear()
            rerank_seconds.clear()
            for attempt in range(ATTEMPTS):
                started = time.monotonic()
                try:
                    summary = pipeline.process_ask(question["question"])
                    text = _flat(summary.get("answer") or "")
                    error = None
                    break
                except Exception as failure:  # noqa: BLE001
                    text, error = "", type(failure).__name__
                    # A lost card and the supervisor's restart (E147) cost one answer, not the rest of the
                    # sample: E141c recorded 39 instant EngineUnreachable while colibri came back.
                    if not _engine_back():
                        break
            done.append({
                "id": question["id"], "arm": arm, "found": question["id"] in shown, "block": len(shown),
                "right": bool(text) and question["answer"].casefold() in text.casefold(),
                "seconds": round(time.monotonic() - started, 1),
                "rerank_seconds": round(rerank_seconds[0], 1) if rerank_seconds else None,
                "error": error, "answer": text,
            })
            path.write_text(json.dumps(done, ensure_ascii=False, indent=1))
    retrieval.search = original_search
    agenda.NOTES_RANKED = notes_ranked
    return done


def report(asked: list[dict], runs: list[dict], arms=ARMS) -> None:
    print(f"questions kept {len(asked)}")
    pairs = {q["id"] for q in asked if all(any(r["id"] == q["id"] and r["arm"] == a for r in runs) for a in arms)}
    for arm in arms:
        rows = [r for r in runs if r["arm"] == arm and r["id"] in pairs and not r["error"]]
        if not rows:
            continue
        found = [r for r in rows if r["found"]]
        seconds = sorted(r["seconds"] for r in rows)
        blocks = sorted(r["block"] for r in rows)
        print(f"{arm:9} answered {len(rows)} · entry in data {len(found)} · right {sum(r['right'] for r in rows)}"
              f" (with the entry: {sum(r['right'] for r in found)}/{len(found)}) · block median "
              f"{blocks[len(blocks) // 2]} · seconds median {seconds[len(seconds) // 2]}")
    by = {(r["id"], r["arm"]): r for r in runs}
    only = {arm: sum(1 for i in pairs if by[(i, arm)]["right"] and not by[(i, other)]["right"])
            for arm, other in (arms[:2], arms[1::-1])}
    print(" · ".join(f"right only {arm} {count}" for arm, count in only.items()))
    errors = [r for r in runs if r["error"]]
    if errors:
        print("errors", len(errors), sorted({r["error"] for r in errors}))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--candidates", type=int, default=30)
    parser.add_argument("--block", type=int, default=10)
    parser.add_argument("--arms", default="fused,reranked", help="two of fused, reranked, room")
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DIR)):
        sys.exit("the scratch dir must not be the real data dir")
    os.environ["GUPPI_DATA_DIR"] = str(scratch)  # before guppi is imported: the copy is the data
    sys.path[:0] = [str(ROOT), str(TOOLS)]
    prepare(scratch)
    from guppi.db.engine import init_db

    init_db()
    from guppi.services import vector_index

    from guppi.services import embeddings

    print("index refreshed:", vector_index.refresh(embedder=embeddings.get()), "entries embedded")
    asked = questions(sample(scratch / "guppi.db", args.n, args.seed), args.n, scratch / "questions.json")
    arms = tuple(args.arms.split(","))
    report(asked, answer_runs(asked, scratch / "answers.json", args.candidates, args.block, arms), arms)


if __name__ == "__main__":
    main()
