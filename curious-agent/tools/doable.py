"""E57: Bob's GUPPI does things. How many of the user's open tasks could GUPPI do itself?

The user's nudge (2026-11-24): "du bist Bob aus dem Bobiverse und du hast dein GUPPI" — and before it: "ob es eine
Aufgabe bearbeiten kann". Bob gives GUPPI orders; GUPPI carries them out and reports. This GUPPI writes down.

A local model sorts each open task (TASK, IDEA, GOAL) of a copy of the real database into what GUPPI could do with
a model and the web alone (research, compare, draft, summarize, plan) and what needs a person (call, go, buy, decide,
meet, make). Prints counts only, never a title — except for --show-category CATEGORY, meant for the category "Lot",
whose entries the agent wrote itself, so the sorting can be checked by eye.

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/doable.py REAL_COPY [--show-category Lot]
"""
import sqlite3
import sys
from collections import Counter
from typing import Literal

from pydantic import BaseModel

SYSTEM = """You sort one open entry of a personal work organizer. Decide whether a software assistant with a language
model, a web search and the user's own notes could carry it out completely on its own, without the user doing
anything but reading the result.

- kind: one of
  research  — find out facts, prices, options, how something works (the result is information)
  compare   — weigh options against each other and recommend one
  draft     — write a text: an email, a letter, a post, an outline, a proposal
  summarize — condense material the user already has
  plan      — break a goal into steps with dates
  person    — needs the user: call, meet, go somewhere, buy, pay, repair, sign, decide, talk to someone, do physical
              work, and also: build, fix, change or run software or any system — the assistant can only write text
- doable: true only when the whole result is a TEXT the user just reads (an answer, a comparison, a draft, a
  summary, a plan) and kind is not person. A task that needs both (research AND then call someone, or research AND
  then change something) is person. When in doubt: person.

Respond with JSON only."""


class Sorting(BaseModel):
    kind: Literal["research", "compare", "draft", "summarize", "plan", "person"]
    doable: bool


def main() -> None:
    copy = sys.argv[1]
    show = sys.argv[sys.argv.index("--show-category") + 1] if "--show-category" in sys.argv else None
    db = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
    query = ("select title, coalesce(notes, ''), category from items where done = 0 and archived_at is null "
             "and type in ('TASK', 'IDEA', 'GOAL') and parent_id is null")
    rows = db.execute(query).fetchall()
    if show:
        rows = [row for row in rows if row[2] == show]

    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm.client import default_client
    from guppi.services import settings

    settings.set("model_standard", "gemma4:e4b")
    client = default_client()
    kinds, doable = Counter(), 0
    for title, notes, _ in rows:
        sorting = client.structured("doable", SYSTEM, f"Entry: {title}\nNotes: {notes[:400]}", Sorting, "gemma4:e4b")
        kinds[sorting.kind] += 1
        doable += sorting.doable
        if show:
            print(f"{'GUPPI ' if sorting.doable else 'person'} {sorting.kind:<9} | {title}")
    print(f"\n{len(rows)} open tasks/ideas/goals{' in ' + show if show else ''}: GUPPI could do {doable} "
          f"({100 * doable // max(len(rows), 1)} %) — kinds {dict(kinds)}")


if __name__ == "__main__":
    main()
