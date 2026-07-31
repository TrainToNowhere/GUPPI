"""JSON export/import (M5), including the archive.

Two input dialects are accepted:

1. This app's own export (snake_case keys, ISO timestamps).
2. The AI Planner Android app's export, as a migration path. Its keys are
   camelCase and its timestamps are epoch milliseconds, so both spellings are
   accepted per field.

Documented decisions:
- SHOPPING_ITEM entries from the Android app are skipped: the work context has
  no shopping lists (plan §1), and there is no type to map them onto.
- Import APPENDS; it never wipes existing data and never overwrites by id.
  Ids are reassigned, so importing the same file twice creates duplicates —
  removing an entry by hand is the tool for that, not a guessing importer.
- Captures, chat history and the inference log are not exported: they are a
  processing trail, not user data, and would dangle without their items.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemLink, ItemType, LinkRelation, Priority

EXPORT_VERSION = 1
SKIPPED_TYPES = {"SHOPPING_ITEM"}

_ITEM_FIELDS = (
    "type", "title", "notes", "category", "tags", "due_at", "end_at", "priority",
    "recurrence", "done", "done_at", "archived_at", "snoozed_until",
    "reminded_at", "created_at", "updated_at",
)


class ImportReport:
    def __init__(self) -> None:
        self.items = 0
        self.links = 0
        self.skipped_shopping = 0
        self.skipped_invalid = 0

    def __repr__(self) -> str:  # pragma: no cover — debugging aid
        return (
            f"ImportReport(items={self.items}, links={self.links}, "
            f"skipped_shopping={self.skipped_shopping}, skipped_invalid={self.skipped_invalid})"
        )


# --- export ---------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def export_data(now: datetime | None = None) -> dict:
    with session() as s:
        items = list(s.scalars(select(Item).order_by(Item.id)).all())
        links = list(s.scalars(select(ItemLink)).all())
    return {
        "app": "workplanner",
        "version": EXPORT_VERSION,
        "exported_at": _iso(now or datetime.now()),
        "items": [
            {
                "id": item.id,
                "type": item.type.value,
                "title": item.title,
                "notes": item.notes,
                "category": item.category,
                "tags": list(item.tags or []),
                "due_at": _iso(item.due_at),
                "end_at": _iso(item.end_at),
                "priority": item.priority.value if item.priority else None,
                "recurrence": item.recurrence,
                "done": item.done,
                "done_at": _iso(item.done_at),
                "archived_at": _iso(item.archived_at),
                "snoozed_until": _iso(item.snoozed_until),
                "reminded_at": _iso(item.reminded_at),
                "created_at": _iso(item.created_at),
                "updated_at": _iso(item.updated_at),
            }
            for item in items
        ],
        "links": [
            {"a_id": link.a_id, "b_id": link.b_id, "relation": link.relation.value} for link in links
        ],
    }


def export_to_file(path: str | Path, now: datetime | None = None) -> int:
    """Write the full export. Returns the number of exported items."""
    data = export_data(now)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(data["items"])


# --- import ---------------------------------------------------------------


def _pick(entry: dict, *names: str):
    for name in names:
        value = entry.get(name)
        if value is not None:
            return value
    return None


def _parse_dt(value) -> datetime | None:
    """ISO string (our export) or epoch milliseconds (Android export)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _parse_tags(value) -> list[str]:
    if isinstance(value, list):
        return [str(tag).strip().lower() for tag in value if str(tag).strip()]
    if isinstance(value, str):
        return [tag.strip().lower() for tag in value.split(",") if tag.strip()]
    return []


def _parse_item(entry: dict) -> dict | None:
    raw_type = str(_pick(entry, "type", "itemType") or "").upper()
    title = _pick(entry, "title", "name")
    if raw_type not in {t.value for t in ItemType} or not title:
        return None
    raw_priority = _pick(entry, "priority")
    priority = None
    if raw_priority is not None and str(raw_priority).upper() in {p.value for p in Priority}:
        priority = Priority(str(raw_priority).upper())
    created_at = _parse_dt(_pick(entry, "created_at", "createdAt")) or datetime.now()
    return {
        "type": ItemType(raw_type),
        "title": str(title).strip(),
        "notes": _pick(entry, "notes", "note"),
        "category": _pick(entry, "category"),
        "tags": _parse_tags(_pick(entry, "tags")),
        "due_at": _parse_dt(_pick(entry, "due_at", "dueAt")),
        "end_at": _parse_dt(_pick(entry, "end_at", "endAt")),
        "priority": priority,
        "recurrence": _pick(entry, "recurrence", "recurrenceRule"),
        "done": bool(_pick(entry, "done", "isDone") or False),
        "done_at": _parse_dt(_pick(entry, "done_at", "doneAt")),
        "archived_at": _parse_dt(_pick(entry, "archived_at", "archivedAt")),
        "snoozed_until": _parse_dt(_pick(entry, "snoozed_until", "snoozedUntil")),
        "reminded_at": _parse_dt(_pick(entry, "reminded_at", "remindedAt")),
        "created_at": created_at,
        "updated_at": _parse_dt(_pick(entry, "updated_at", "updatedAt")) or created_at,
    }


def import_data(payload: dict) -> ImportReport:
    report = ImportReport()
    id_map: dict[str, int] = {}

    with session() as s:
        for entry in payload.get("items") or []:
            if not isinstance(entry, dict):
                report.skipped_invalid += 1
                continue
            if str(_pick(entry, "type", "itemType") or "").upper() in SKIPPED_TYPES:
                report.skipped_shopping += 1
                continue
            fields = _parse_item(entry)
            if fields is None:
                report.skipped_invalid += 1
                continue
            item = Item(**fields)
            s.add(item)
            s.flush()  # need the new id for the link mapping
            old_id = _pick(entry, "id")
            if old_id is not None:
                id_map[str(old_id)] = item.id
            report.items += 1

        for entry in payload.get("links") or []:
            if not isinstance(entry, dict):
                report.skipped_invalid += 1
                continue
            a_id = id_map.get(str(_pick(entry, "a_id", "aId")))
            b_id = id_map.get(str(_pick(entry, "b_id", "bId")))
            raw_relation = str(_pick(entry, "relation") or LinkRelation.RELATED.value).upper()
            if a_id is None or b_id is None or a_id == b_id:
                report.skipped_invalid += 1  # link to a skipped or unknown entry
                continue
            relation = (
                LinkRelation(raw_relation)
                if raw_relation in {r.value for r in LinkRelation}
                else LinkRelation.RELATED
            )
            s.merge(ItemLink(a_id=a_id, b_id=b_id, relation=relation))
            report.links += 1
    return report


def import_from_file(path: str | Path) -> ImportReport:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON object with an 'items' list")
    return import_data(payload)
