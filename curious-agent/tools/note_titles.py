"""E50: does the model title a long dictated note the way the user would?

Ground truth is the user's own correction: in their real data, 10 of 18 notes from dictations of 30+ words were
retitled by hand. This replays those sentences through the local model and scores each new title against the title
the entry has *now* (the user's, or the model's when the user kept it). It prints scores only, never a text — the
sentences and titles are the user's, and a prompt tuned on what I cannot see cannot be tuned to its wording.

    .venv/bin/python curious-agent/tools/note_titles.py COPY_OF_guppi.db EMPTY_DIR [--prompt FILE] [--learn [--loo]]

--learn: before each note, the user's earlier renames (model title -> user title, only those whose entry was last
changed before this capture) go into the prompt as examples of how the user names notes.
--loo: with --learn, the examples are the user's *other* renames (leave-one-out) — the steady state once renames
are stored, without ever showing a note its own answer.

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


def cases(db_path: str) -> list[tuple[str, datetime, str, str, datetime]]:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    out = []
    for cid, js in db.execute("select capture_id, summary_json from chat_messages where capture_id is not null"):
        raw, at = db.execute("select raw_text, created_at from captures where id=?", (cid,)).fetchone()
        if len(raw.split()) < 30:
            continue
        for entry in json.loads(js).get("created", []):
            row = db.execute("select title, updated_at from items where id=?", (entry["id"],)).fetchone()
            if entry["type"] == "NOTE" and row:
                out.append((raw, datetime.fromisoformat(at), entry["title"], row[0], datetime.fromisoformat(row[1])))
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
    loo = "--loo" in sys.argv
    for index, (raw, at, first, final, _) in enumerate(real):
        if loo:
            # Steady state: the user's other renames, never this note's own — style may transfer, the answer may not.
            earlier = [(a, b) for i, (_, _, a, b, _) in enumerate(real) if i != index and a != b][-5:]
        else:
            # A rename counts as known only if it was made before this capture. updated_at is the latest change, so a
            # rename may be older than it — this errs on the side of fewer examples, never on seeing the future.
            earlier = [(a, b) for _, _, a, b, renamed in real if renamed < at and a != b][-5:]
        learned["block"] = (
            "\n\nThe user renamed earlier note titles (yours -> theirs). Title new notes the way they do:\n"
            + "\n".join(f'- "{a}" -> "{b}"' for a, b in earlier)
        ) if earlier else ""
        try:
            items = pipeline._parse_items(raw, at).items
        except Exception as error:  # a runaway answer is a result too: no title, score 0
            print(f"failed    {type(error).__name__}")
            items = []
        notes = [i for i in items if i.type == "NOTE"] or items
        new = notes[0].title if notes else ""
        group = "kept" if first == final else "retitled"
        then, now = f1(first, final), f1(new, final)
        totals[group][0] += then
        totals[group][1] += now
        totals[group][2] += 1
        print(f"{group:<9} then {then:.2f}  now {now:.2f}  items {len(items)}  examples {len(earlier)}")
    for group, (then, now, n) in totals.items():
        if n:
            print(f"{group}: n={n}  mean then {then / n:.2f}  now {now / n:.2f}")


if __name__ == "__main__":
    main()
