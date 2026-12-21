"""E140: real captures that ended as "Nichts angewandt." — chance, or what the model always does with them?

Since 2026-11-20, 8 typed sentences (probe words like "test" left out) were captured without attached entries and
ended with an empty summary: the parse call decided no entry, no change, no question. Twice the user typed the
sentence again, longer, within 15 minutes (ideas.md, "An empty decision is a lost sentence").

Replayed here on a COPY of the database (sqlite3 -readonly .backup) with the capture's own time as "now":
- the parse call (`Pipeline._parse_items`), ROUNDS times: entries / change / question each round;
- the commands call (`parse_commands`) once: would reading the empty decision as a possible change find a command?

Only counts and booleans are printed; nothing of the sentences. Per-capture results stay in the scratch dir.

Usage: .venv/bin/python curious-agent/tools/empty_decisions.py <scratch dir> [--rounds 3] [--since 2026-11-20]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL_DIR = Path.home() / ".local/share/GUPPI"
PROBE = re.compile(r"^\W*(test\w*|hallo|hi|ping|probe|asdf|x+|\.+|ok)\W*$", re.I)


def empty_captures(db: Path, since: str) -> list[dict]:
    """Typed captures without attached entries whose chat summary holds nothing."""
    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select cp.id, cp.raw_text, cp.created_at, cp.context_items, m.summary_json from captures cp "
        "join chat_messages m on m.capture_id = cp.id where cp.mode = 'CAPTURE' and cp.created_at >= ? order by cp.id",
        (since,),
    ).fetchall()
    out = []
    for capture_id, raw, at, context, summary in rows:
        data = json.loads(summary or "{}")
        attached = json.loads(context) if context else None
        if any(data[key] for key in data) or attached or PROBE.match(raw):
            continue
        out.append({"id": capture_id, "text": raw, "at": at})
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--since", default="2026-11-20")
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DIR)):
        sys.exit("the scratch dir must not be the real data dir")
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ["GUPPI_DATA_DIR"] = str(scratch)  # before guppi is imported: the copy is the data
    sys.path.insert(0, str(ROOT))
    if not (scratch / "guppi.db").exists():
        subprocess.run(["sqlite3", "-readonly", str(REAL_DIR / "guppi.db"), f".backup '{scratch / 'guppi.db'}'"],
                       check=True)
    from guppi.db.engine import init_db

    init_db()
    from guppi import pipeline as pipeline_module
    from guppi.llm import prompts
    from guppi.llm.client import default_client
    from guppi.pipeline import ParsedCommands, Pipeline

    captures = empty_captures(scratch / "guppi.db", args.since)
    path = scratch / "replay.json"
    done = {r["id"]: r for r in json.loads(path.read_text())} if path.exists() else {}
    pipeline = Pipeline(default_client())
    for capture in captures:
        earlier = done.get(capture["id"])
        if earlier and isinstance(earlier.get("commands"), int):
            continue
        now = datetime.fromisoformat(capture["at"])
        rounds = earlier["rounds"] if earlier else []  # a failed commands call is redone, the parse rounds kept
        for _ in range(args.rounds - len(rounds)):
            try:
                parsed = pipeline._parse_items(capture["text"], now)
                rounds.append({"items": len(parsed.items), "change": parsed.changes_existing,
                               "question": parsed.asks_question})
            except Exception as failure:  # noqa: BLE001 — a measurement records failures
                rounds.append({"error": type(failure).__name__})
        try:
            commands = pipeline.client.structured(
                "parse_commands", prompts.load("parse_commands"),
                pipeline_module._user_message(capture["text"], now), ParsedCommands, pipeline_module._model(),
            )
            command_count = len(commands.commands)
        except Exception as failure:  # noqa: BLE001
            command_count = type(failure).__name__
        done[capture["id"]] = {"id": capture["id"], "words": len(capture["text"].split()), "rounds": rounds,
                               "commands": command_count}
        path.write_text(json.dumps(list(done.values()), indent=1))

    rows = list(done.values())
    print(f"captures {len(rows)} · rounds each {args.rounds}")
    for row in rows:
        shape = " ".join("E" if r.get("error") else
                         f"{r['items']}{'c' if r['change'] else ''}{'q' if r['question'] else ''}" for r in row["rounds"])
        print(f"  #{row['id']} words {row['words']:2} · parse rounds [{shape}] · commands {row['commands']}")
    empty = sum(1 for row in rows for r in row["rounds"] if not r.get("error") and not r["items"]
                and not r["change"] and not r["question"])
    print(f"empty decisions {empty} of {sum(len(row['rounds']) for row in rows)} rounds")


if __name__ == "__main__":
    main()
