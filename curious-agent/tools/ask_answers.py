"""E125: does colibri answer a question about the back of a long note better since E122?

E122 made `format_items` show the passage around the searched word instead of the note's
start, and measured that the word reaches the prompt (2 → 172 of 180). This bench asks
whether the *answer* follows: for a sample of long notes, colibri writes one question
whose short answer stands literally in the note's back part (after NOTES_FEW characters,
not in its start). Each question then runs through the real `Pipeline.process_ask` on a
COPY of the database twice: once with the searched words passed on (the E122 excerpt),
once without (the old start-of-note excerpt). Recorded: was the note among the data,
and does the answer contain the expected answer text.

Privacy: the real DB is only copied (sqlite3 -readonly .backup). Questions, answers and
per-note results stay in the scratch dir given as argument; only counts are printed.

Usage: .venv/bin/python curious-agent/tools/ask_answers.py <scratch-dir> [--n 12] [--seed 7]
       (rerunnable: questions and finished runs are kept in the scratch dir)
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

REAL_DB = Path.home() / ".local/share/GUPPI/guppi.db"
PASSAGE = 1600  # how much of the back part colibri sees when it writes the question
QUESTION_PROMPT = (
    "Hier ist ein Abschnitt aus einer langen Notiz im persönlichen Organizer einer Person.\n"
    "Schreibe eine kurze Frage auf Deutsch, die diese Person Wochen später an ihren Organizer stellen könnte, "
    "und deren Antwort genau in diesem Abschnitt steht. Die Antwort muss kurz sein (ein Wort, eine Zahl, ein Name "
    "oder höchstens fünf Wörter) und wörtlich so im Abschnitt vorkommen.\n"
    'Antworte nur mit JSON: {"question": "...", "answer": "..."}\n\n'
)


def copy_db(target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return
    # The sqlite3 shell copies from a read-only handle; nothing here opens the real file for writing.
    subprocess.run(["sqlite3", "-readonly", str(REAL_DB), f".backup '{target}'"], check=True)


def _flat(text: str) -> str:
    return " ".join((text or "").split())


def sample(db: Path, head: int, n: int, seed: int) -> list[dict]:
    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select id, coalesce(notes, '') from items where type = 'NOTE' and archived_at is null "
        "and external_source is null order by id"
    ).fetchall()
    long_notes = [(i, _flat(t)) for i, t in rows if len(_flat(t)) > head + 200]
    picked = random.Random(seed).sample(long_notes, min(n * 2, len(long_notes)))  # some questions get dropped
    return [{"id": i, "head": t[:head], "passage": t[head:head + PASSAGE]} for i, t in picked]


def questions(notes: list[dict], n: int, path: Path) -> list[dict]:
    """One question per note by colibri; kept only when its answer stands in the back part
    and not in the start — otherwise the old excerpt would have shown it too."""
    out = json.loads(path.read_text()) if path.exists() else []
    tried = {q["id"] for q in out}
    from pydantic import BaseModel

    from guppi.db.engine import init_db

    init_db()
    from guppi.llm import colibri
    from guppi.services import settings

    class Asked(BaseModel):
        question: str
        answer: str

    model = settings.get("model_standard") or colibri.served_model()  # as pipeline._model() does
    engine = colibri.client()
    for note in notes:
        if sum(1 for q in out if q["kept"]) >= n:
            break
        if note["id"] in tried:
            continue
        try:
            asked = engine.structured("bench_questions", QUESTION_PROMPT, note["passage"], Asked, model)
            answer = _flat(asked.answer)
            kept = bool(answer) and answer.casefold() in note["passage"].casefold() \
                and answer.casefold() not in note["head"].casefold()
            out.append({"id": note["id"], "question": asked.question, "answer": answer, "kept": kept})
        except Exception as failure:  # noqa: BLE001 — a measurement records failures
            out.append({"id": note["id"], "question": "", "answer": "", "kept": False,
                        "error": type(failure).__name__})
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return [q for q in out if q["kept"]]


def answer_runs(asked: list[dict], path: Path) -> list[dict]:
    from guppi.db.engine import init_db

    init_db()
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import agenda

    done = json.loads(path.read_text()) if path.exists() else []
    seen = {(r["id"], r["mode"]) for r in done}
    original = agenda.format_items
    shown: list = []
    mode = {"value": "passage"}

    def bench_format(items, *args, **kwargs):
        shown[:] = [item.id for item in items]
        if mode["value"] == "start":
            kwargs.pop("keywords", None)  # the excerpt as it was before E122
        return original(items, *args, **kwargs)

    agenda.format_items = bench_format
    pipeline = Pipeline(default_client())
    for question in asked:
        for which in ("start", "passage"):
            if (question["id"], which) in seen:
                continue
            mode["value"] = which
            shown.clear()
            started = time.monotonic()
            try:
                summary = pipeline.process_ask(question["question"])
                text = _flat(summary.get("answer") or "")
                error = None
            except Exception as failure:  # noqa: BLE001
                text, error = "", type(failure).__name__
            done.append({
                "id": question["id"], "mode": which, "found": question["id"] in shown,
                "right": bool(text) and question["answer"].casefold() in text.casefold(),
                "seconds": round(time.monotonic() - started, 1), "error": error, "answer": text,
            })
            path.write_text(json.dumps(done, ensure_ascii=False, indent=1))
    return done


def report(asked: list[dict], runs: list[dict]) -> None:
    print(f"questions kept {len(asked)}")
    for which in ("start", "passage"):
        rows = [r for r in runs if r["mode"] == which and not r["error"]]
        if not rows:
            continue
        found = [r for r in rows if r["found"]]
        right = sum(r["right"] for r in rows)
        right_found = sum(r["right"] for r in found)
        seconds = sorted(r["seconds"] for r in rows)
        print(f"{which:8} answered {len(rows)} · note in data {len(found)} · right {right}"
              f" (of those with the note: {right_found}/{len(found)}) · seconds median {seconds[len(seconds) // 2]}")
    errors = [r for r in runs if r["error"]]
    if errors:
        print("errors", len(errors), sorted({r["error"] for r in errors}))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--n", type=int, default=12)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DB.parent)):
        sys.exit("the scratch dir must not be the real data dir")
    os.environ["GUPPI_DATA_DIR"] = str(scratch)
    copy_db(scratch / "guppi.db")
    from guppi.services import agenda

    notes = sample(scratch / "guppi.db", agenda.NOTES_FEW, args.n, args.seed)
    asked = questions(notes, args.n, scratch / "questions.json")
    report(asked, answer_runs(asked, scratch / "answers.json"))


if __name__ == "__main__":
    main()
