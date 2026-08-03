"""Outbox operations: enqueue, chat history, manual retry, undo.

Undo of a capture is the ONLY place that deletes items for real (§5): created
entries are removed permanently, applied commands are reverted from their
stored before-values.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from mindunload.db.engine import session
from mindunload.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    Item,
    ItemLink,
    LinkRelation,
)
from mindunload.services import items as items_service
from mindunload.services import settings

log = logging.getLogger(__name__)


def enqueue(
    raw_text: str,
    mode: CaptureMode = CaptureMode.CAPTURE,
    audio_path: str | None = None,
    audio_seconds: float | None = None,
) -> Capture:
    """Put an input into the outbox. A recorded capture also carries its audio,
    so the chat can play back what was actually said."""
    capture = Capture(
        raw_text=raw_text.strip(),
        mode=mode,
        status=CaptureStatus.PENDING,
        audio_path=audio_path,
        audio_seconds=audio_seconds,
    )
    with session() as s:
        s.add(capture)
        s.flush()
    return capture


def get(capture_id: int) -> Capture | None:
    with session() as s:
        return s.get(Capture, capture_id)


def retry(capture_id: int) -> None:
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is not None and capture.status == CaptureStatus.FAILED:
            capture.status = CaptureStatus.PENDING
            capture.error_message = None


def history(
    limit: int = 50, mode: CaptureMode | None = None
) -> list[tuple[Capture, ChatMessage | None]]:
    """Chat history, oldest first: captures (user bubbles) with their result
    message. The morning briefing lives on the Today dashboard, not here.

    With a mode, only that mode's conversation — the four modes are four
    different conversations (a captured entry, a question, a review, a
    meeting), and reading them interleaved was reading none of them.
    """
    with session() as s:
        query = select(Capture).order_by(Capture.created_at.desc(), Capture.id.desc()).limit(limit)
        if mode is not None:
            query = query.where(Capture.mode == mode)
        captures = list(s.scalars(query).all())
        messages = {
            m.capture_id: m
            for m in s.scalars(
                select(ChatMessage).where(ChatMessage.capture_id.in_([c.id for c in captures]))
            ).all()
        }
    rows = [(c, messages.get(c.id)) for c in captures]
    rows.sort(key=lambda pair: pair[0].created_at)
    return rows[-limit:]


# --- what arrived while you were looking somewhere else ---------------------

SEEN_KEY = "chat_seen_{mode}"


def _seen_at(mode: CaptureMode) -> datetime:
    """When this mode's transcript was last looked at.

    A mode nobody has opened yet starts counting from now rather than from the
    beginning of time — otherwise switching the chat to per-mode transcripts
    would greet an existing user with a badge for every answer they have ever
    read.
    """
    key = SEEN_KEY.format(mode=mode.value)
    raw = settings.get(key)
    if raw:
        try:
            return datetime.fromisoformat(raw)
        except ValueError:  # a hand-edited settings row must not break the chat
            pass
    now = datetime.now()
    settings.set(key, now.isoformat())
    return now


def mark_seen(mode: CaptureMode, now: datetime | None = None) -> None:
    """The user is looking at this transcript — nothing in it is new."""
    settings.set(SEEN_KEY.format(mode=mode.value), (now or datetime.now()).isoformat())


def unseen_counts() -> dict[CaptureMode, int]:
    """Per mode: results that arrived since it was last looked at.

    Only finished ones — a capture still being processed has nothing to read
    yet, and would count itself down again the moment it does.
    """
    counts = {}
    with session() as s:
        for mode in CaptureMode:
            counts[mode] = (
                s.query(Capture)
                .filter(
                    Capture.mode == mode,
                    Capture.status.in_([CaptureStatus.DONE, CaptureStatus.FAILED]),
                    Capture.processed_at.is_not(None),
                    Capture.processed_at > _seen_at(mode),
                )
                .count()
            )
    return counts


def clear_history(mode: CaptureMode | None = None) -> int:
    """Drop the chat transcript. Returns how many captures went.

    Only the conversation goes: whatever a capture created — items, links —
    stays, because those are the user's data, not the chat's. A capture still
    being worked on is left alone so the worker does not lose it mid-flight.

    With a mode, only that mode's conversation goes: the chat shows one mode at
    a time, and a button that clears more than what is on screen is a trap.
    """
    with session() as s:
        query = select(Capture).where(
            Capture.status.in_([CaptureStatus.DONE, CaptureStatus.FAILED])
        )
        if mode is not None:
            query = query.where(Capture.mode == mode)
        captures = list(s.scalars(query).all())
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
            # A recording outlives nothing: with its bubble gone there is
            # nothing left that could play or re-transcribe it.
            _remove_audio(capture)
            s.delete(capture)
    return len(ids)


def _remove_audio(capture: Capture) -> None:
    if not capture.audio_path:
        return
    try:
        Path(capture.audio_path).unlink(missing_ok=True)
    except OSError:  # noqa: PERF203 — a locked/missing file must not stop the clear
        log.warning("could not remove recording %s", capture.audio_path, exc_info=True)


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
                    from mindunload.db.models import Priority

                    value = Priority(value)
                setattr(item, field, value)
            if applied["action"] == "COMPLETE" and "done" in before:
                item.done = before["done"]
            if applied["action"] == "DELETE":
                item.archived_at = None

        summary["undone"] = True
        message.summary_json = summary
        return True
