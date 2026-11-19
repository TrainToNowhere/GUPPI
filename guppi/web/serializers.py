"""JSON shapes for the web frontend.

The UI speaks JSON; the services remain the source of truth. This module only
decides how a row is written down — it never reads or writes the database.
"""

from __future__ import annotations

from datetime import date, datetime

from guppi.db.models import Capture, ChatMessage, Item, PlanDraft, PlanSuggestion
from guppi.services import capture as capture_service


def _iso(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(timespec="minutes")
    return value.isoformat()


def item(item: Item, raw_input: str | None = None) -> dict:
    """One entry as JSON.

    raw_input is the text of the capture the entry came from. It is passed in
    rather than looked up here: this module never reads the database, and a
    lookup per row would add a query to every list payload. Only the
    single-item endpoints (get, patch) fill it; list payloads carry None.
    """
    return {
        "id": item.id,
        "type": item.type.value,
        "title": item.title,
        "notes": item.notes,
        "category": item.category,
        "tags": list(item.tags or []),
        "due_at": _iso(item.due_at),
        "end_at": _iso(item.end_at),
        "priority": item.priority.value if item.priority is not None else None,
        "recurrence": item.recurrence,
        "recurrence_exceptions": list(item.recurrence_exceptions or []),
        "done": bool(item.done),
        "done_at": _iso(item.done_at),
        "archived_at": _iso(item.archived_at),
        "snoozed_until": _iso(item.snoozed_until),
        "all_day": bool(item.all_day),
        "external_source": item.external_source,
        "parent_id": item.parent_id,
        "start_at": _iso(item.start_at),
        "plan_kind": item.plan_kind.value if item.plan_kind is not None else None,
        "is_milestone": bool(item.is_milestone),
        "created_at": _iso(item.created_at),
        "updated_at": _iso(item.updated_at),
        "raw_input": raw_input,
    }


def capture(row: Capture) -> dict:
    attached = row.context_items or []
    live = {item.id for item in capture_service.context_entries(row)} if attached else set()
    return {
        "id": row.id,
        "raw_text": row.raw_text,
        "mode": row.mode.value,
        "status": row.status.value,
        "error_message": row.error_message,
        "audio_path": row.audio_path,
        "audio_seconds": row.audio_seconds,
        # A deleted entry keeps its badge, struck through and no longer a link.
        "context": [{**entry, "gone": entry["id"] not in live} for entry in attached],
        "created_at": _iso(row.created_at),
        "processed_at": _iso(row.processed_at),
    }


def message(row: ChatMessage | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "capture_id": row.capture_id,
        "summary": row.summary_json or {},
        "created_at": _iso(row.created_at),
    }


def plan_suggestion(row: PlanSuggestion) -> dict:
    return {
        "id": row.id,
        "source_item_id": row.source_item_id,
        "parent_suggestion_id": row.parent_suggestion_id,
        "title": row.title,
        "notes": row.notes,
        "start_at": _iso(row.start_at),
        "due_at": _iso(row.due_at),
        "is_milestone": bool(row.is_milestone),
        "priority": row.priority.value if row.priority is not None else None,
        "position": row.position,
    }


def appointment(row: dict) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "start_at": _iso(row["start_at"]),
        "end_at": _iso(row["end_at"]),
        "all_day": row["all_day"],
    }


def plan_draft(row: PlanDraft | None) -> dict | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "status": row.status.value,
        "error_message": row.error_message,
        "created_at": _iso(row.created_at),
    }
