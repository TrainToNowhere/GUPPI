"""E82: does today's Ask path find the entry a question is about — or is RAG needed?

The user's question (2026-11-25): are general questions about stored entries answered
efficiently by the Ask path (ask_query keywords/period -> agenda.search + entry_query ->
the list to the answer model), or does it need vector search? Measured before deciding.

For a fixed random sample of real, not archived entries colibri writes two
questions the owner might ask later: a natural one, and one in other words (no content
word of the title) — the second is where keyword search should fail and embeddings help.
Each question runs through `Pipeline.process_ask` on a COPY of the database with the
user's own models; the answer call is replaced, so only the retrieval runs. Recorded:
is the entry among the data given to the answer model, how many entries, how many
characters of prompt.

Privacy: the real DB is only copied (sqlite .backup, read only). Questions and per-entry
results stay in the scratch directory given as argument; only counts are printed.

Usage: .venv/bin/python curious-agent/tools/ask_recall.py <scratch-dir> [--n 40] [--seed 7]
       (the scratch dir gets the DB copy, questions.json and results.json; rerunnable,
       questions are generated once)
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import statistics
import subprocess
import sys
import time
from pathlib import Path

REAL_DB = Path.home() / ".local/share/GUPPI/guppi.db"
QUESTION_PROMPT = (
    "Hier ist ein Eintrag aus dem persönlichen Organizer einer Person.\n"
    "Schreibe zwei kurze Fragen auf Deutsch, die diese Person Wochen später an ihren Organizer stellen könnte, "
    "um genau diese Information wiederzufinden (nicht: um sie anzulegen).\n"
    "- natural: so, wie man spontan fragt.\n"
    "- paraphrased: mit anderen Worten — kein Inhaltswort aus dem Titel darf vorkommen (Synonyme, Umschreibung).\n"
    'Antworte nur mit JSON: {"natural": "...", "paraphrased": "..."}\n\n'
)


def copy_db(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return
    # The sqlite3 shell copies from a read-only handle; nothing here opens the real file for writing.
    subprocess.run(["sqlite3", "-readonly", str(REAL_DB), f".backup '{target}'"], check=True)


def sample(db: Path, n: int, seed: int) -> list[dict]:
    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select id, type, title, coalesce(notes, '') from items where archived_at is null order by id"
    ).fetchall()
    picked = random.Random(seed).sample(rows, n)
    return [{"id": r[0], "type": r[1], "title": r[2], "notes": r[3][:600]} for r in picked]


def questions(entries: list[dict], path: Path) -> list[dict]:
    """Two questions per entry, written by colibri (the user's choice, 2026-11-26) —
    the model named in the copy's settings, so the same engine the Ask path uses."""
    out = json.loads(path.read_text()) if path.exists() else []
    if len(out) == len(entries):
        return out
    from pydantic import BaseModel

    from guppi.db.engine import init_db

    init_db()
    from guppi.llm import colibri
    from guppi.services import settings

    class Asked(BaseModel):
        natural: str
        paraphrased: str

    # Unset means the model colibri has loaded, as pipeline._model() reads it (E125).
    model = settings.get("model_standard") or colibri.served_model()
    if not colibri.is_colibri(model):
        sys.exit(f"the standard model in the copy is not a colibri model: {model}")
    engine = colibri.client()
    done = {question["id"] for question in out}
    for entry in entries:
        if entry["id"] in done:
            continue
        text = f"Typ: {entry['type']}\nTitel: {entry['title']}\nNotizen: {entry['notes'] or '-'}"
        asked = engine.structured("bench_questions", QUESTION_PROMPT, text, Asked, model)
        out.append({"id": entry["id"], "natural": asked.natural, "paraphrased": asked.paraphrased})
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


def retrieve(asked: list[dict], path: Path) -> list[dict]:
    from guppi.db.engine import init_db

    init_db()
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import agenda

    done = json.loads(path.read_text()) if path.exists() else []
    seen = {(r["id"], r["kind"]) for r in done}
    shown: list = []
    original = agenda.format_items

    def spy(items, *args, **kwargs):
        shown[:] = [item.id for item in items]
        return original(items, *args, **kwargs)

    agenda.format_items = spy
    client = default_client()
    prompt: list[str] = []

    def no_answer(feature, system, user, model, **kwargs):
        prompt[:] = [user]
        return "."  # not empty: since E104 an empty answer is an error, and every run failed (E129)

    client.generate = no_answer  # only the retrieval runs
    pipeline = Pipeline(client)
    resolved: list = []
    resolve = pipeline._resolve_query

    def spy_query(raw_text, now):
        result = resolve(raw_text, now)
        resolved[:] = [result]
        return result

    pipeline._resolve_query = spy_query
    for question in asked:
        for kind in ("natural", "paraphrased"):
            if (question["id"], kind) in seen or not question[kind]:
                continue
            started = time.monotonic()
            try:
                pipeline.process_ask(question[kind])
                error = None
            except Exception as failure:  # noqa: BLE001 — a measurement records failures
                error = type(failure).__name__
            done.append({
                "id": question["id"], "kind": kind, "found": question["id"] in shown, "count": len(shown),
                "chars": len(prompt[0]) if prompt else 0, "seconds": round(time.monotonic() - started, 1),
                "error": error,
                # What ask_query made of it — shapes only, no words.
                "keywords": len(resolved[0][0].keywords) if resolved else None,
                "period": bool(resolved and (resolved[0][1] or resolved[0][2])),
                "about": resolved[0][0].about if resolved else None,
                "filters": bool(resolved and (resolved[0][0].categories or resolved[0][0].tags)),
            })
            resolved.clear()
            shown.clear()
            prompt.clear()
            path.write_text(json.dumps(done, indent=1))
    return done


_STOP = set(
    "der die das den dem des ein eine einen einem einer und oder aber ich mir mich mein meine meinen meiner wir "
    "was wie wo wer wann warum welche welcher welches welchen ist sind war habe hab hat haben gibt gab es zu zum "
    "zur von vom mit für fuer auf an am im in aus bei über ueber noch schon nicht kein keine nur auch denn mal "
    "dass da hier dort wieder bitte etwas alles alle sich sie er man so um bis nach vor als wenn ob".split()
)


def _terms(text: str) -> list[str]:
    import re

    words = re.findall(r"[a-zäöüß0-9]+", text.casefold())
    # A crude stem: German inflection lives in the last letters.
    return [word[:6] for word in words if word not in _STOP and len(word) > 2]


_BM25: dict = {}


def bm25_ranking(db: Path, text: str) -> list[int]:
    """Entry ids by BM25 over title, notes, category and tags — no model, no download.
    The index is built once per database (ask_vectors.py ranks with the same one)."""
    import math
    from collections import Counter

    if db not in _BM25:
        rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
            "select id, title, coalesce(notes,''), coalesce(category,''), coalesce(tags,'') from items "
            "where archived_at is null"
        ).fetchall()
        docs = {r[0]: Counter(_terms(" ".join(r[1:]))) for r in rows}
        lengths = {i: sum(c.values()) for i, c in docs.items()}
        _BM25[db] = (docs, lengths, sum(lengths.values()) / len(lengths),
                     Counter(term for counts in docs.values() for term in counts))
    docs, lengths, average, frequency = _BM25[db]
    total = len(docs)
    query = _terms(text)

    def score(doc: int) -> float:
        counts, value = docs[doc], 0.0
        for term in query:
            if term not in counts:
                continue
            idf = math.log(1 + (total - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = counts[term]
            value += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths[doc] / average))
        return value

    return sorted(docs, key=score, reverse=True)


def lexical(db: Path, asked: list[dict], k: int = 10) -> None:
    for kind in ("natural", "paraphrased"):
        hits = ranks = 0
        for question in asked:
            ranked = bm25_ranking(db, question[kind])[:k]
            if question["id"] in ranked:
                hits += 1
                ranks += ranked.index(question["id"]) + 1
        print(f"bm25 {kind:12} top{k} {hits}/{len(asked)}" + (f" · mean rank {ranks / hits:.1f}" if hits else ""))


def report(results: list[dict]) -> None:
    for kind in ("natural", "paraphrased"):
        rows = [r for r in results if r["kind"] == kind and not r["error"]]
        if not rows:
            continue
        found = sum(r["found"] for r in rows)
        print(
            f"{kind:12} found {found}/{len(rows)} · entries median {statistics.median(r['count'] for r in rows)}"
            f" max {max(r['count'] for r in rows)} · prompt chars median {statistics.median(r['chars'] for r in rows):.0f}"
            f" max {max(r['chars'] for r in rows)} · query s median {statistics.median(r['seconds'] for r in rows)}"
        )
        empty = sum(1 for r in rows if r["count"] == 0)
        print(f"{'':12} empty data {empty}")
    errors = [r for r in results if r["error"]]
    if errors:
        print("errors", len(errors), sorted({r["error"] for r in errors}))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--n", type=int, default=40)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DB.parent)):
        sys.exit("the scratch dir must not be the real data dir")
    os.environ["GUPPI_DATA_DIR"] = str(scratch)
    copy_db(scratch / "guppi.db")
    entries = sample(scratch / "guppi.db", args.n, args.seed)
    asked = questions(entries, scratch / "questions.json")
    print("questions", len(asked))
    lexical(scratch / "guppi.db", asked)
    report(retrieve(asked, scratch / "results.json"))


if __name__ == "__main__":
    main()
