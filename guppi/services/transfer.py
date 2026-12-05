"""JSON export/import (M5), including the archive.

Two input dialects are accepted:

1. This app's own export (snake_case keys, ISO timestamps).
2. The AI Planner Android app's export, as a migration path. Its keys are
   camelCase and its timestamps are epoch milliseconds, so both spellings are
   accepted per field. Its successor MindUnload keys the entries by their id
   (`"items": {"25": {...}}`) and keeps research answers apart
   (`"researchNotes"`); those go into the notes of their entry, as this app
   writes a research (E172).

Documented decisions:
- SHOPPING_ITEM entries from the Android app arrive as SHOPPING_ITEM: the
  desktop has its own Einkäufe page now, and the Android list name is carried
  in the category so the lists stay lists.
- Import APPENDS; it never wipes existing data and never overwrites by id.
  Ids are reassigned. An entry keeps its sync id, so the mail sync knows it as
  the same entry on another device, and one whose sync id is already here is
  skipped — importing the same file twice doubles nothing (E171). An entry
  without a sync id (older exports, other apps) is skipped when one of the same
  type, title, notes and due date is here already: 334 of MindUnload's 408
  entries were on the desktop through the mail sync, without its ids (E172).
  Mirrors are the exception: a calendar/Jira/Confluence entry keeps its origin
  (external_source, external_id) through export and import, so the next sync
  updates it, and one already here is skipped — its source owns it (E108).
- The category list and the remembered tag spellings travel along under
  "settings" and are added to what is there, never overwriting. Nothing else
  of the settings does: no password, token or device of this machine.
- Captures, chat history and the inference log are not exported: they are a
  processing trail, not user data, and would dangle without their items.

The same export is what runs on its own once a day, into a folder the user
points at (see the "automatic export" section at the bottom): a backup nobody
makes is a backup nobody has, and a menu entry you have to remember is exactly
the friction this app is trying to remove.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, time
from pathlib import Path

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, PlanKind, Priority
from guppi.services import mail_sync, research, settings

log = logging.getLogger(__name__)

EXPORT_VERSION = 1
# Kept as a named set so an older payload with an unsupported type is still
# reported rather than silently swallowed.
SKIPPED_TYPES: set[str] = set()

_ITEM_FIELDS = (
    "type", "title", "notes", "category", "tags", "due_at", "end_at", "priority",
    "recurrence", "recurrence_exceptions", "done", "done_at", "archived_at", "snoozed_until",
    "reminded_at", "created_at", "updated_at",
    # The planner (services/planner.py). parent_id is the parent's id in the
    # export; the import maps it onto the new id.
    "parent_id", "start_at", "plan_kind", "is_milestone",
)


class ImportReport:
    def __init__(self) -> None:
        self.items = 0
        self.skipped_shopping = 0
        self.skipped_invalid = 0
        # Mirrors (calendar, Jira) that are here already: their source owns
        # them, and the database holds one row per origin.
        self.skipped_existing = 0
        self.categories_added = 0

    def __repr__(self) -> str:  # pragma: no cover — debugging aid
        return (
            f"ImportReport(items={self.items}, skipped_shopping={self.skipped_shopping}, "
            f"skipped_invalid={self.skipped_invalid})"
        )


# --- export ---------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


# The subscribed calendar brings its appointments back by itself: they stay out of a backup (the user, task 1640).
NOT_BACKED_UP_SOURCES = ("ics",)


def export_data(now: datetime | None = None) -> dict:
    with session() as s:
        items = list(
            s.scalars(
                select(Item)
                .where(Item.external_source.is_(None) | Item.external_source.not_in(NOT_BACKED_UP_SOURCES))
                .order_by(Item.id)
            ).all()
        )
    return {
        "app": "guppi",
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
                "recurrence_exceptions": list(item.recurrence_exceptions or []),
                "done": item.done,
                "done_at": _iso(item.done_at),
                "archived_at": _iso(item.archived_at),
                "snoozed_until": _iso(item.snoozed_until),
                "reminded_at": _iso(item.reminded_at),
                "created_at": _iso(item.created_at),
                "updated_at": _iso(item.updated_at),
                "parent_id": item.parent_id,
                "start_at": _iso(item.start_at),
                "plan_kind": item.plan_kind.value if item.plan_kind else None,
                "is_milestone": bool(item.is_milestone),
                # What a restore needs to be the same calendar: an all-day entry
                # is not one at midnight, and a mirror that loses its origin is
                # an own entry the next sync creates a second time (E108).
                "all_day": bool(item.all_day),
                "external_source": item.external_source,
                "external_id": item.external_id,
                "sync_id": item.sync_id,
                # A summary is the model's time (four an hour); its hash says whether it still fits the note (E174).
                "summary": item.summary,
                "summary_hash": item.summary_hash,
                "summary_at": _iso(item.summary_at),
            }
            for item in items
        ],
        "settings": _structure(),
    }


def _structure() -> dict:
    """What the user built besides the entries: the category list and the
    remembered tag spellings. An allow-list on purpose: passwords, tokens and
    this machine's devices never go into a plain JSON file (E108)."""
    from guppi.services import tag_variants, taxonomy

    return {"categories": taxonomy.categories(), "tag_aliases": tag_variants.aliases()}


def _restore_structure(structure: dict, report: "ImportReport") -> None:
    """Add what the backup knows to what is here — never overwrite: a category
    joins the end of the list, a spelling is only learnt if it is unknown."""
    from guppi.services import tag_variants, taxonomy

    for name in structure.get("categories") or []:
        if not isinstance(name, str) or taxonomy.resolve_category(name) is not None:
            continue
        try:
            taxonomy.add_category(name)
            report.categories_added += 1
        except ValueError:
            continue  # unreadable or the list is full: the entries still keep their category
    known = tag_variants.aliases()
    aliases = structure.get("tag_aliases") or {}
    for variant, target in (aliases.items() if isinstance(aliases, dict) else []):
        if str(variant) in known:
            continue
        try:
            tag_variants.remember(str(variant), str(target))
        except ValueError:
            continue


def export_to_file(path: str | Path, now: datetime | None = None) -> int:
    """Write the full export. Returns the number of exported items.

    Written next to the target and renamed at the end: a backup interrupted by
    a full disk leaves the previous day's file intact instead of half of this
    one. That is the whole point of having yesterday's file.
    """
    data = export_data(now)
    target = Path(path)
    partial = target.with_name(target.name + ".part")
    try:
        partial.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        partial.replace(target)
    except OSError:
        partial.unlink(missing_ok=True)  # a half-written file is not a backup
        raise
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
        try:
            return datetime.fromtimestamp(value / 1000)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _parse_tags(value, keep_case: bool = False) -> list[str]:
    """Foreign exports are lowercased as always; GUPPI's own backup comes back as it was written (E174)."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return []
    tags = [str(tag).strip() for tag in value if str(tag).strip()]
    return tags if keep_case else [tag.lower() for tag in tags]


def _parse_item(entry: dict, own: bool = False) -> dict | None:
    raw_type = str(_pick(entry, "type", "itemType") or "").upper()
    title = _pick(entry, "title", "name")
    if raw_type not in {t.value for t in ItemType} or not title:
        return None
    raw_priority = _pick(entry, "priority")
    priority = None
    if raw_priority is not None and str(raw_priority).upper() in {p.value for p in Priority}:
        priority = Priority(str(raw_priority).upper())
    created_at = _parse_dt(_pick(entry, "created_at", "createdAt")) or datetime.now()
    # The Android shopping page groups by list name; on the desktop the list
    # name is the category, which is also what the Einkäufe page groups by.
    category = _pick(entry, "category") or (
        _pick(entry, "listName") if raw_type == "SHOPPING_ITEM" else None
    )
    raw_kind = str(_pick(entry, "plan_kind") or "").upper()
    notes = _pick(entry, "notes", "note")
    if notes is None and raw_type == "SHOPPING_ITEM":
        notes = _pick(entry, "quantity")
    start_at = _parse_dt(_pick(entry, "start_at"))
    due_at = _parse_dt(_pick(entry, "due_at", "dueAt"))
    plan_kind = PlanKind(raw_kind) if raw_kind in {k.value for k in PlanKind} else None
    if plan_kind is not None and (start_at is None or due_at is None or start_at > due_at):
        return None  # a plan keeps a whole period; without one the planner cannot draw it
    return {
        "type": ItemType(raw_type),
        "title": str(title).strip(),
        "notes": notes,
        "category": category,
        "tags": _parse_tags(_pick(entry, "tags"), keep_case=own),
        "due_at": due_at,
        "end_at": _parse_dt(_pick(entry, "end_at", "endAt")),
        "priority": priority,
        "recurrence": _pick(entry, "recurrence", "recurrenceRule"),
        "recurrence_exceptions": [str(value) for value in (_pick(entry, "recurrence_exceptions", "recurrenceExceptions") or [])],
        "done": bool(_pick(entry, "done", "isDone") or False),
        "done_at": _parse_dt(_pick(entry, "done_at", "doneAt")),
        "archived_at": _parse_dt(_pick(entry, "archived_at", "archivedAt")),
        "snoozed_until": _parse_dt(_pick(entry, "snoozed_until", "snoozedUntil")),
        "reminded_at": _parse_dt(_pick(entry, "reminded_at", "remindedAt")),
        "created_at": created_at,
        "updated_at": _parse_dt(_pick(entry, "updated_at", "updatedAt")) or created_at,
        "start_at": start_at,
        "plan_kind": plan_kind,
        "is_milestone": bool(_pick(entry, "is_milestone") or False),
        "all_day": bool(_pick(entry, "all_day", "allDay") or False),
        "external_source": _pick(entry, "external_source") or None,
        "external_id": _pick(entry, "external_id") or None,
        "sync_id": str(_pick(entry, "sync_id", "syncId") or "").strip() or None,
        "summary": (_pick(entry, "summary") or None) if own else None,
        "summary_hash": (_pick(entry, "summary_hash") or None) if own else None,
        "summary_at": _parse_dt(_pick(entry, "summary_at")) if own else None,
    }


def _leads_to_plan(item: Item, wanted: dict[int, int | None], by_id: dict[int, Item]) -> bool:
    """Does the step's wanted parent chain end in a live plan, without a loop?

    Mirrors planner._check_parent for rows that have no database parents yet: a
    plan is never nested, the parent is live, and following the parents reaches
    a plan.
    """
    if item.plan_kind is not None:
        return False
    seen = {item.id}
    current = wanted.get(item.id)
    while current is not None and current not in seen:
        parent = by_id.get(current)
        if parent is None or parent.archived_at is not None:
            return False
        if parent.plan_kind is not None:
            return True
        seen.add(current)
        current = wanted.get(current)
    return False


def _same(type_: ItemType, title: str, notes: str | None, due_at: datetime | None) -> tuple:
    """What makes two entries without a sync id the same: case and spacing aside, nothing may differ — but a
    research answer added to the notes (by a sync or by an import of `researchNotes`) does not make another entry."""
    own = (notes or "").split(research.NOTE_HEADING, 1)[0]
    return (type_, " ".join(title.split()).casefold(), " ".join(own.split()), due_at)


def _entries(payload: dict) -> list:
    raw = payload.get("items") or []
    return list(raw.values()) if isinstance(raw, dict) else list(raw)  # MindUnload keys them by id


def _add_research(s, payload: dict, id_map: dict[str, int]) -> None:
    """MindUnload's research answers, into the notes of their entry — once, however often the file is imported."""
    for note in payload.get("researchNotes") or []:
        if not isinstance(note, dict):
            continue
        item_id = id_map.get(str(note.get("itemId")))
        summary = str(note.get("summary") or "").strip()
        item = s.get(Item, item_id) if item_id is not None else None
        if item is None or not summary or summary in (item.notes or ""):
            continue  # an entry deleted in the app, or the answer is there already
        sources = [
            research.SearchResult(str(source.get("title") or source.get("url")), str(source["url"]), "")
            for source in note.get("sources") or []
            if isinstance(source, dict) and source.get("url")
        ]
        block = research.as_note(summary, sources)
        item.notes = f"{item.notes.rstrip()}\n\n{block}" if (item.notes or "").strip() else block


def import_data(payload: dict) -> ImportReport:
    report = ImportReport()
    own = payload.get("app") == "guppi"
    id_map: dict[str, int] = {}
    parents: list[tuple[Item, str]] = []

    with session() as s:
        here = {
            _same(row.type, row.title, row.notes, row.due_at): row.id
            for row in s.scalars(select(Item)).all()
        }
        for entry in _entries(payload):
            if not isinstance(entry, dict):
                report.skipped_invalid += 1
                continue
            if str(_pick(entry, "type", "itemType") or "").upper() in SKIPPED_TYPES:
                report.skipped_invalid += 1
                continue
            fields = _parse_item(entry, own)
            if fields is None:
                report.skipped_invalid += 1
                continue
            if fields["external_id"] and not fields["external_source"]:
                fields["external_id"] = None  # an origin without a source names nothing
            if fields["external_id"] and s.scalar(
                select(Item.id).where(
                    Item.external_source == fields["external_source"],
                    Item.external_id == fields["external_id"],
                )
            ):
                report.skipped_existing += 1
                continue
            if fields["sync_id"] and s.scalar(select(Item.id).where(Item.sync_id == fields["sync_id"])):
                report.skipped_existing += 1
                continue
            same = _same(fields["type"], fields["title"], fields["notes"], fields["due_at"])
            if not fields["sync_id"] and same in here:
                report.skipped_existing += 1
                old_id = _pick(entry, "id")
                if old_id is not None:
                    id_map[str(old_id)] = here[same]  # its research still finds it
                continue
            if not fields["sync_id"]:
                del fields["sync_id"]  # the model gives a new one
            item = Item(**fields)
            s.add(item)
            s.flush()  # need the new id for the link mapping
            if "sync_id" in fields:
                # The device it came from knows this state: the mail sync has nothing to tell it.
                item.sync_hash = mail_sync.item_fingerprint(item)
            here[same] = item.id
            old_id = _pick(entry, "id")
            if old_id is not None:
                id_map[str(old_id)] = item.id
            old_parent = _pick(entry, "parent_id")
            if old_parent is not None:
                parents.append((item, str(old_parent)))
            report.items += 1

        # Plan steps: the parent is known once every entry has its new id. A
        # parent that is not in the payload, or that does not lead to a plan,
        # leaves the step without one (the rules of planner._check_parent).
        wanted = {item.id: id_map.get(old_parent) for item, old_parent in parents}
        by_id = {item.id: item for item, _ in parents}
        by_id.update({new_id: s.get(Item, new_id) for new_id in id_map.values()})
        for item, _ in parents:
            if _leads_to_plan(item, wanted, by_id):
                item.parent_id = wanted[item.id]

        _add_research(s, payload, id_map)

        # A "links" list in an older export is skipped without a word: the
        # entries are imported, the relations between them are not a thing this
        # app has any more (categories and tags are how they are found).
    structure = payload.get("settings")
    if isinstance(structure, dict):
        _restore_structure(structure, report)
    return report


# --- the automatic export --------------------------------------------------

# What the files are called and how many of them stay. One per day, named by
# the day: a folder of backups you cannot tell apart is a folder you stop
# opening.
AUTO_PREFIX = "guppi-"
AUTO_PATTERN = "guppi-????-??-??.json"
AUTO_TIME = "20:00"
AUTO_KEEP = 30


def auto_dir() -> Path | None:
    """The folder backups go into, or None when the feature is off."""
    configured = (settings.get("export_dir") or "").strip()
    return Path(configured).expanduser() if configured else None


def auto_is_due(now: datetime | None = None) -> bool:
    """Is today's backup still owed? False when no folder is configured.

    Once a day from the configured time onwards — and, when the app was closed
    at that time, at the first chance after it. Missed backups are caught up
    rather than skipped: the export is a copy of the database, and "I opened the
    app at 22:00" is no reason to have no copy of that day.
    """
    if auto_dir() is None:
        return False
    now = now or datetime.now()
    if now.time() < _auto_time():
        return False
    last = _last_attempt()
    return last is None or last.date() != now.date()


def _auto_time() -> time:
    try:
        return datetime.strptime(settings.get("export_time") or AUTO_TIME, "%H:%M").time()
    except ValueError:  # a hand-edited row must not stop the backup
        return datetime.strptime(AUTO_TIME, "%H:%M").time()


def _auto_keep() -> int:
    try:
        return max(0, int((settings.get("export_keep") or str(AUTO_KEEP)).strip()))
    except ValueError:
        return AUTO_KEEP


def _last_attempt() -> datetime | None:
    try:
        return datetime.fromisoformat(settings.get("export_last") or "")
    except ValueError:
        return None


def auto_export(now: datetime | None = None) -> Path | None:
    """Write today's backup and prune the folder. Returns the file, or None.

    The attempt is noted even when it failed: a backup folder on a share that
    is not mounted must be retried tomorrow, not every minute for the rest of
    the evening. The error stays visible in the settings, which is where the
    user set the folder up in the first place.
    """
    now = now or datetime.now()
    directory = auto_dir()
    if directory is None:
        return None

    target = auto_file(now)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        export_to_file(target, now)
        kept = prune(directory, _auto_keep())
        settings.set("export_last", now.isoformat())
        settings.set("export_last_error", "")
        log.info("automatic export written to %s, %s file(s) kept", target, kept)
        return target
    except OSError as error:
        settings.set("export_last", now.isoformat())
        settings.set("export_last_error", f"{type(error).__name__}: {error}")
        log.warning("automatic export to %s failed: %s", directory, error)
        return None


def auto_file(now: datetime) -> Path:
    """The file a backup of that day is written to — one per day, named by it."""
    directory = auto_dir()
    name = f"{AUTO_PREFIX}{now:%Y-%m-%d}.json"
    return directory / name if directory is not None else Path(name)


def prune(directory: Path, keep: int) -> int:
    """Delete the oldest backups beyond `keep`. Returns how many are left.

    Only files this app wrote are touched — the folder may be the user's own
    backup directory, and a tidy-up that eats other people's files is worse than
    no tidy-up at all.
    """
    files = sorted(directory.glob(AUTO_PATTERN))
    if keep <= 0 or len(files) <= keep:
        return len(files)
    for old in files[: len(files) - keep]:
        try:
            old.unlink()
        except OSError:  # noqa: PERF203 — a locked file must not stop the rest
            log.warning("could not remove old backup %s", old, exc_info=True)
    return len(list(directory.glob(AUTO_PATTERN)))
