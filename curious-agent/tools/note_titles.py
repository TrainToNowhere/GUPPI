"""E50: does the model title a long dictated note the way the user would?

Ground truth is the user's own correction: in their real data, 10 of 18 notes from dictations of 30+ words were
retitled by hand. This replays those sentences through the local model and scores each new title against the title
the entry has *now* (the user's, or the model's when the user kept it). It prints scores only, never a text — the
sentences and titles are the user's, and a prompt tuned on what I cannot see cannot be tuned to its wording.

    .venv/bin/python curious-agent/tools/note_titles.py COPY_OF_guppi.db EMPTY_DIR [--prompt FILE] [--learn]

--learn: before each note, the user's earlier renames (model title -> user title, only those made from captures
before this one) go into the prompt as examples of how the user names notes.

Score: word overlap (F1) on 5-letter prefixes, so "Projektupdate"/"Projektupdates" match.
"""
import json
import os
import re
import sqlite3
import sys
from datetime import datetime


def words(text: str) -> set[str]:
    return {w.casefold()[:5] for w in re.findall(r"\w{3,}", text or "")}


def f1(a: str, b: str) -> float:
    x, y = words(a), words(b)
    if not x or not y:
        return 0.0
    common = len(x & y)
    return 0.0 if not common else 2 * common / (len(x) + len(y))


def cases(db_path: str) -> list[tuple[str, datetime, str, str]]:
    db = sqlite3.connect(db_path)
    out = []
    for cid, js in db.execute("select capture_id, summary_json from chat_messages where capture_id is not null"):
        raw, at = db.execute("select raw_text, created_at from captures where id=?", (cid,)).fetchone()
        if len(raw.split()) < 30:
            continue
        for entry in json.loads(js).get("created", []):
            row = db.execute("select title from items where id=?", (entry["id"],)).fetchone()
            if entry["type"] == "NOTE" and row:
                out.append((raw, datetime.fromisoformat(at), entry["title"], row[0]))
    return out


def main() -> None:
    real = cases(sys.argv[1])
    os.environ["GUPPI_DATA_DIR"] = sys.argv[2]
    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm import prompts
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline

    if "--prompt" in sys.argv:
        replacement = open(sys.argv[sys.argv.index("--prompt") + 1], encoding="utf-8").read()
        original = prompts.load
        prompts.load = lambda name, with_language_rule=True: (
            replacement + (prompts.language_rule() if with_language_rule else "")
            if name == "parse_items" else original(name, with_language_rule)
        )

    learned = {"block": ""}
    if "--learn" in sys.argv:
        loader = prompts.load
        prompts.load = lambda name, with_language_rule=True: (
            loader(name, with_language_rule) + learned["block"] if name == "parse_items"
            else loader(name, with_language_rule)
        )

    pipeline = Pipeline(default_client())
    totals = {"retitled": [0.0, 0.0, 0], "kept": [0.0, 0.0, 0]}
    for raw, at, first, final in real:
        earlier = [(a, b) for _, when, a, b in real if when < at and a != b][-5:]
        learned["block"] = (
            "\n\nThe user renamed earlier note titles (yours -> theirs). Title new notes the way they do:\n"
            + "\n".join(f'- "{a}" -> "{b}"' for a, b in earlier)
        ) if earlier else ""
        parsed = pipeline._parse_items(raw, at)
        notes = [i for i in parsed.items if i.type == "NOTE"] or parsed.items
        new = notes[0].title if notes else ""
        group = "kept" if first == final else "retitled"
        then, now = f1(first, final), f1(new, final)
        totals[group][0] += then
        totals[group][1] += now
        totals[group][2] += 1
        print(f"{group:<9} then {then:.2f}  now {now:.2f}  items {len(parsed.items)}  examples {len(earlier)}")
    for group, (then, now, n) in totals.items():
        if n:
            print(f"{group}: n={n}  mean then {then / n:.2f}  now {now / n:.2f}")


if __name__ == "__main__":
    main()
