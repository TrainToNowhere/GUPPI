"""E184 (GUPPI #1672): does the Ask path fetch what a two-part question needs?

The user, 2026-12-05: "der fragenmodus geht nicht vollständig auf die frage ein, er sucht nur stur, ob er zu wörtern
aus der frage infos in guppi findet." Before changing anything: a question with two parts needs data for both parts,
and only then can the answer model speak about both. This counts that — on a copy, with the answer call replaced, so
the numbers are about fetching and not about the model's wording.

The witnesses come from the database itself (this week's open tasks, entries of a tag, what was finished last week),
so a result is checked by entry id. Nothing personal is printed: only counts, per question and in sum. The questions
and ids stay in the scratch directory.

Usage: .venv/bin/python curious-agent/tools/ask_parts.py <scratch-dir> [--tags 4]
       (needs colibri: the question resolution is a model call, as in the app)
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ask_recall import REAL_DB, copy_db  # noqa: E402 — the same copy, read-only, and the same guard rails


def _ids(db: Path, sql: str, params: tuple = ()) -> list[int]:
    return [row[0] for row in sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(sql, params)]


def witnesses(db: Path, now: datetime, tags: int) -> dict:
    """The two halves a question can ask for, as sets of entry ids — the database names them, not a model."""
    week_end = now + timedelta(days=7)
    week_start = now - timedelta(days=1)
    due_this_week = _ids(
        db,
        "select id from items where archived_at is null and done = 0 and due_at is not null "
        "and due_at >= ? and due_at <= ? order by due_at",
        (week_start.isoformat(sep=" "), week_end.isoformat(sep=" ")),
    )
    done_last_week = _ids(
        db,
        "select id from items where done = 1 and done_at is not null and done_at >= ? and done_at <= ? "
        "order by done_at desc",
        ((now - timedelta(days=8)).isoformat(sep=" "), now.isoformat(sep=" ")),
    )
    busy = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select tags from items where archived_at is null and coalesce(tags, '') != ''"
    ).fetchall()
    counts: dict[str, int] = {}
    for (raw,) in busy:
        for tag in json.loads(raw or "[]"):
            counts[tag] = counts.get(tag, 0) + 1
    top = [tag for tag, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])) if count >= 2][:tags]
    tagged: dict[str, list[int]] = {}
    for tag in top:
        tagged[tag] = [
            row[0]
            for row in sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
                "select id, tags from items where archived_at is null and tags like ?", (f"%{tag}%",)
            )
            if tag in json.loads(row[1] or "[]")
        ]
    return {"due": due_this_week, "done": done_last_week, "tagged": tagged}


def questions(found: dict) -> list[dict]:
    """Questions with two parts, each part with its own witnesses from the database."""
    out: list[dict] = []
    tags = list(found["tagged"])
    for index, tag in enumerate(tags):
        if found["due"] and found["tagged"][tag]:
            out.append({
                "text": f"Was muss ich diese Woche erledigen und was habe ich zu #{tag} notiert?",
                "parts": {"due": found["due"], "tag": found["tagged"][tag]},
                "kind": "period+subject",
            })
    for index in range(0, len(tags) - 1, 2):
        first, second = tags[index], tags[index + 1]
        if found["tagged"][first] and found["tagged"][second]:
            out.append({
                "text": f"Was weiß ich zu #{first} und zu #{second}?",
                "parts": {"first": found["tagged"][first], "second": found["tagged"][second]},
                "kind": "subject+subject",
            })
    if found["done"] and found["due"]:
        for wording in (
            "Was habe ich in den letzten Tagen geschafft und was steht diese Woche noch an?",
            "Was ist zuletzt fertig geworden, und was ist als Nächstes fällig?",
        ):
            out.append({
                "text": wording,
                "parts": {"done": found["done"], "due": found["due"]},
                "kind": "past+future",
            })
    return out


def run(asked: list[dict], path: Path) -> list[dict]:
    from guppi.db.engine import init_db

    init_db()
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import agenda

    done = json.loads(path.read_text()) if path.exists() else []
    answered = {row["index"] for row in done}
    shown: list[int] = []
    resolved: list = []
    original = agenda.format_items

    def spy(items, *args, **kwargs):
        shown[:] = [item.id for item in items]
        return original(items, *args, **kwargs)

    agenda.format_items = spy
    client = default_client()

    def no_answer(feature, system, user, model, **kwargs):
        return "."  # only the retrieval runs

    client.generate = no_answer
    pipeline = Pipeline(client)
    resolve = pipeline._resolve_query

    def spy_query(raw_text, now):
        result = resolve(raw_text, now)
        resolved[:] = [result]
        return result

    pipeline._resolve_query = spy_query
    for index, question in enumerate(asked):
        if index in answered:
            continue
        try:
            pipeline.process_ask(question["text"])
            error = None
        except Exception as failure:  # noqa: BLE001 — a measurement records failures
            error = f"{type(failure).__name__}: {failure}"[:200]
        reached = set(shown)
        query = resolved[0][0] if resolved else None
        row = {
            "index": index,
            "kind": question["kind"],
            "error": error,
            "entries": len(shown),
            "asked": {
                "keywords": len(query.keywords) if query else None,
                "about": query.about if query else None,
                "period": bool(resolved and (resolved[0][1] or resolved[0][2])),
                "tags": len(query.tags) if query else None,
                "categories": len(query.categories) if query else None,
            },
            "parts": {
                name: {"wanted": len(ids), "in_data": len(reached & set(ids))}
                for name, ids in question["parts"].items()
            },
        }
        row["both"] = all(part["in_data"] > 0 for part in row["parts"].values())
        done.append(row)
        path.write_text(json.dumps(done, indent=1))
        shown.clear()
        resolved.clear()
    return done


def report(rows: list[dict]) -> None:
    if not rows:
        print("no questions")
        return
    both = sum(1 for row in rows if row["both"])
    print(f"questions {len(rows)} · both parts in the data {both}/{len(rows)}")
    for name in ("due", "tagged", "first", "second", "done"):
        pass
    per_part: dict[str, list[int]] = {}
    for row in rows:
        for name, part in row["parts"].items():
            per_part.setdefault(name, []).append(1 if part["in_data"] else 0)
    for name, values in per_part.items():
        print(f"  part {name:7} covered {sum(values)}/{len(values)}")
    for kind in sorted({row["kind"] for row in rows}):
        subset = [row for row in rows if row["kind"] == kind]
        print(f"  {kind:16} both {sum(1 for row in subset if row['both'])}/{len(subset)}")
    empty = sum(1 for row in rows if row["entries"] == 0)
    print(f"  questions whose data stayed empty: {empty}/{len(rows)}")
    for row in rows:
        asked = row.get("asked") or {}
        if row["entries"] == 0:
            print(
                f"  empty #{row['index']} {row['kind']}: keywords {asked.get('keywords')} about {asked.get('about')}"
                f" period {asked.get('period')} tags {asked.get('tags')} categories {asked.get('categories')}"
            )
    median = sorted(row["entries"] for row in rows)[len(rows) // 2]
    print(f"  entries in the data: median {median}, max {max(row['entries'] for row in rows)}")
    errors = [row["error"] for row in rows if row["error"]]
    if errors:
        print("errors", len(errors), sorted(set(errors))[:3])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--tags", type=int, default=4)
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DB.parent)):
        sys.exit("the scratch dir must not be the real data dir")
    os.environ["GUPPI_DATA_DIR"] = str(scratch)
    copy_db(scratch / "guppi.db")
    found = witnesses(scratch / "guppi.db", datetime.now(), args.tags)
    asked = questions(found)
    (scratch / "questions.json").write_text(json.dumps(asked, indent=1))
    print("questions", len(asked))
    report(run(asked, scratch / "results.json"))


if __name__ == "__main__":
    main()
