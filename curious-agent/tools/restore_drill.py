"""Restore drill (E174): would a backup bring this GUPPI back?

Copies a database (read only, sqlite backup API), exports the copy the way the
nightly backup does, imports that file into an empty instance and compares
entry by entry. Prints counts only — never a title or a note.

    .venv/bin/python curious-agent/tools/restore_drill.py ~/.local/share/GUPPI/guppi.db /some/workdir

The workdir gets copy.db and empty.db; delete it afterwards.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

FIELDS = (
    "type", "title", "notes", "category", "tags", "due_at", "end_at", "priority", "recurrence",
    "recurrence_exceptions", "done", "done_at", "archived_at", "snoozed_until", "reminded_at", "created_at",
    "updated_at", "start_at", "plan_kind", "is_milestone", "all_day", "external_source", "external_id",
    "summary",
)


def _copy(source: Path, target: Path) -> None:
    # The sqlite3 shell copies from a read-only handle (as ask_recall.copy_db); nothing opens the real file to write.
    subprocess.run(["sqlite3", "-readonly", str(source), f".backup '{target}'"], check=True)


def _rows(engine, Item, session) -> list:
    with session() as s:
        return list(s.query(Item).order_by(Item.id).all())


def _key(item) -> tuple:
    return (item.sync_id or "", item.type.value, item.created_at)


def main(source: str, workdir: str) -> None:
    work = Path(workdir).expanduser()
    work.mkdir(parents=True, exist_ok=True)
    os.environ["GUPPI_DATA_DIR"] = str(work)  # nothing of the drill touches the real data folder

    from guppi.db import engine as db_engine
    from guppi.db.engine import session
    from guppi.db.models import Capture, ChatMessage, Item, ItemEvent
    from guppi.services import transfer

    copy, empty = work / "copy.db", work / "empty.db"
    for path in (copy, empty):
        path.unlink(missing_ok=True)
    _copy(Path(source).expanduser(), copy)

    db_engine.init_db(f"sqlite:///{copy}")
    payload = json.loads(json.dumps(transfer.export_data()))  # through JSON, as the file goes
    before = _rows(db_engine, Item, session)
    with session() as s:
        outside = {
            "captures (chat turns)": s.query(Capture).count(),
            "chat_messages": s.query(ChatMessage).count(),
            "item_events (history)": s.query(ItemEvent).count(),
        }
    print(f"backup size: {len(json.dumps(payload)) / 1e6:.1f} MB, entries {len(payload['items'])}")

    db_engine.init_db(f"sqlite:///{empty}")
    report = transfer.import_data(payload)
    after = _rows(db_engine, Item, session)
    print(f"imported {report.items}, skipped existing {report.skipped_existing}, invalid {report.skipped_invalid}")
    print(f"entries before {len(before)}, after {len(after)}")

    by_key = {}
    for item in after:
        by_key.setdefault(_key(item), []).append(item)
    missing = Counter()
    differs = Counter()
    parent_lost = 0
    old_ids = {item.id: item for item in before}
    for item in before:
        twins = by_key.get(_key(item)) or []
        match = next((t for t in twins if t.title == item.title), None)
        if match is None:
            missing[item.type.value] += 1
            continue
        for field in FIELDS:
            a, b = getattr(item, field), getattr(match, field)
            if hasattr(a, "value"):
                a, b = a.value, getattr(b, "value", b)
            if field in ("tags", "recurrence_exceptions"):
                a, b = list(a or []), list(b or [])
            if bool(a) is False and bool(b) is False:
                continue
            if a != b:
                differs[field] += 1
        if item.parent_id is not None and match.parent_id is None:
            parent_lost += 1
    print("missing after restore by type:", dict(missing) or "none")
    print("fields that differ (count of entries):", dict(differs) or "none")
    print("plan steps that lost their parent:", parent_lost)
    print("not in the backup at all:", outside)
    _ = old_ids


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
