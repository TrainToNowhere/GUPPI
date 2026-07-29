"""Outbox operations: enqueue, chat history, manual retry, undo.

Undo of a capture is the ONLY place that deletes items for real (§5): created
entries are removed permanently, applied commands are reverted from their
stored before-values.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    Item,
    ItemLink,
    LinkRelation,
)
from workplanner.services import items as items_service


def enqueue(raw_text: str, mode: CaptureMode = CaptureMode.CAPTURE) -> Capture:
    capture = Capture(raw_text=raw_text.strip(), mode=mode, status=CaptureStatus.PENDING)
    with session() as s:
        s.add(capture)
        s.flush()
    return capture


def retry(capture_id: int) -> None:
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is not None and capture.status == CaptureStatus.FAILED:
            capture.status = CaptureStatus.PENDING
            capture.error_message = None


def history(limit: int = 50) -> list[tuple[Capture, ChatMessage | None]]:
    """Chat history, oldest first: captures (user bubbles) with their result
    message. The morning briefing lives on the Today dashboard, not here."""
    with session() as s:
        captures = list(
            s.scalars(select(Capture).order_by(Capture.created_at.desc(), Capture.id.desc()).limit(limit)).all()
        )
        messages = {
            m.capture_id: m
            for m in s.scalars(
                select(ChatMessage).where(ChatMessage.capture_id.in_([c.id for c in captures]))
            ).all()
        }
    rows = [(c, messages.get(c.id)) for c in captures]
    rows.sort(key=lambda pair: pair[0].created_at)
    return rows[-limit:]


def clear_history() -> int:
    """Drop the chat transcript. Returns how many captures went.

    Only the conversation goes: whatever a capture created — items, links —
    stays, because those are the user's data, not the chat's. A capture still
    being worked on is left alone so the worker does not lose it mid-flight.
    """
    with session() as s:
        captures = list(
            s.scalars(
                select(Capture).where(
                    Capture.status.in_([CaptureStatus.DONE, CaptureStatus.FAILED])
                )
            ).all()
        )
        ids = [c.id for c in captures]
        if not ids:
            return 0
        # Items keep their history but must stop pointing at a row that is gone.
        for item in s.scalars(select(Item).where(Item.source_capture_id.in_(ids))).all():
            item.source_capture_id = None
        for message in s.scalars(
            select(ChatMessage).where(ChatMessage.capture_id.in_(ids))
        ).all():
            s.delete(message)
        for capture in captures:
            s.delete(capture)
    return len(ids)


def undo(message_id: int) -> bool:
    """Revert everything a processed capture did. Returns False if already undone."""
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None or message.summary_json.get("undone"):
            return False
        summary = dict(message.summary_json)

        for created in summary.get("created", []):
            items_service.delete_permanently(created["id"])
        for a_id, b_id, relation in summary.get("link_keys", []):
            s.query(ItemLink).filter_by(a_id=a_id, b_id=b_id, relation=LinkRelation(relation)).delete()

        for applied in summary.get("applied", []):
            item = s.get(Item, applied["item_id"])
            if "link" in applied:
                a_id, b_id, relation = applied["link"]
                s.query(ItemLink).filter_by(a_id=a_id, b_id=b_id, relation=LinkRelation(relation)).delete()
                continue
            if item is None:
                continue
            before = applied.get("before", {})
            for field, value in before.items():
                if field in ("done_at", "due_at", "archived_at") and value is not None:
                    value = datetime.fromisoformat(value)
                if field == "priority" and value is not None:
                    from workplanner.db.models import Priority

                    value = Priority(value)
                setattr(item, field, value)
            if applied["action"] == "COMPLETE" and "done" in before:
                item.done = before["done"]
            if applied["action"] == "DELETE":
                item.archived_at = None

        summary["undone"] = True
        message.summary_json = summary
        return True
