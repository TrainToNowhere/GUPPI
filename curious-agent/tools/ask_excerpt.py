"""E122: does the answer model see the passage the search found — or only the start of the note?

`agenda.search` matches a keyword anywhere in an entry's notes, but `agenda.format_items`
hands the answer model the first NOTES_FEW (≤ 3 entries) or NOTES_EACH characters of
each note. A word that sits further back finds the right note and shows the wrong part.

For every active own note longer than NOTES_FEW, one probe word is picked from its tail:
a word of 7+ letters that does not occur in the note's first NOTES_FEW characters. The
probe runs agenda.search([word]) on a COPY of the database, then format_items(...,
include_notes=True) like process_ask does; recorded is whether the note was found and
whether the word is in the text the model gets. When format_items takes `keywords`
(after E122), it is passed, so the same probe measures before and after.

Privacy: the real DB is only copied (sqlite .backup, opened read only). No word, title
or text is printed — counts only.

Usage: .venv/bin/python curious-agent/tools/ask_excerpt.py <scratch-dir> [--seed 7]
"""

from __future__ import annotations

import argparse
import inspect
import random
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

WORD = re.compile(r"[A-Za-zÄÖÜäöüß]{7,}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    from platformdirs import user_data_dir

    source = Path(user_data_dir("GUPPI", appauthor=False)) / "guppi.db"
    scratch = Path(args.scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    copy = scratch / "guppi-copy.db"
    copy.unlink(missing_ok=True)
    subprocess.run(["sqlite3", "-readonly", str(source), f".backup '{copy}'"], check=True)

    from guppi.db import engine as db_engine
    from guppi.db.engine import session
    from guppi.db.models import Item, ItemType
    from guppi.services import agenda
    from sqlalchemy import select

    db_engine.init_db(f"sqlite:///{copy}")
    takes_keywords = "keywords" in inspect.signature(agenda.format_items).parameters
    rng = random.Random(args.seed)

    with session() as s:
        notes = [
            (item.id, item.notes)
            for item in s.scalars(
                select(Item).where(Item.type == ItemType.NOTE, Item.archived_at.is_(None),
                                   Item.external_source.is_(None))
            )
            if len(" ".join((item.notes or "").split())) > agenda.NOTES_FEW
        ]

    probed = found = visible = 0
    by_size = {"few": [0, 0], "many": [0, 0]}  # [found, visible]
    for item_id, text in notes:
        flat = " ".join(text.split())
        head = flat[: agenda.NOTES_FEW].lower()
        candidates = sorted({w for w in WORD.findall(flat[agenda.NOTES_FEW:]) if w.lower() not in head})
        if not candidates:
            continue
        word = rng.choice(candidates)
        probed += 1
        hits = agenda.search([word])
        if not any(hit.id == item_id for hit in hits):
            continue
        found += 1
        kwargs = {"keywords": [word]} if takes_keywords else {}
        block = agenda.format_items(hits, include_status=True, include_notes=True, **kwargs)
        size = "few" if len(hits) <= 3 else "many"
        by_size[size][0] += 1
        # The note's own excerpt: the block line that follows its title line.
        own = _excerpt_of(block, hits, item_id)
        if word.lower() in own.lower():
            visible += 1
            by_size[size][1] += 1

    print(f"format_items takes keywords: {takes_keywords}")
    print(f"long notes {len(notes)}, probed {probed}, found by search {found}, word visible to the model {visible}")
    for size, (f, v) in by_size.items():
        print(f"  {size:<4} ({'≤3' if size == 'few' else '>3'} hits): found {f}, visible {v}")
    return 0


def _excerpt_of(block: str, hits, item_id: int) -> str:
    """The notes line of one entry in the block (entries keep their order)."""
    entries = block.split("\n- [")
    index = [hit.id for hit in hits].index(item_id)
    return entries[index] if index < len(entries) else ""


if __name__ == "__main__":
    sys.exit(main())
