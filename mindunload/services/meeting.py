"""The wiki draft a recorded meeting produces: edit it, then accept it.

A MEETING capture is the only one whose result is a proposal rather than a
change (pipeline.process_meeting): the condensed page goes back into the chat,
the user corrects whatever the model misheard, and only `accept()` writes it —
as a note, which is what the wiki is made of.

The draft lives in the chat message it came with, so it survives a restart and
an edit is never lost to a refresh of the view.
"""

from __future__ import annotations

from mindunload.db.engine import session
from mindunload.db.models import ChatMessage, Item, ItemType
from mindunload.services import items as items_service


def draft(message_id: int) -> dict | None:
    """The stored draft of a message: {"title": ..., "text": ...}, or None."""
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return None
        return message.summary_json.get("meeting")


def save_draft(message_id: int, title: str | None = None, text: str | None = None) -> None:
    """Keep what the user has edited so far, without accepting it yet."""
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return
        summary = dict(message.summary_json)
        meeting = dict(summary.get("meeting") or {})
        if title is not None:
            meeting["title"] = title.strip()
        if text is not None:
            meeting["text"] = text
        summary["meeting"] = meeting
        message.summary_json = summary  # reassigned: a JSON column tracks no in-place edits


def accepted_item(message_id: int) -> Item | None:
    """The wiki entry this draft was accepted into, if it was."""
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return None
        item_id = message.summary_json.get("accepted_item_id")
    return items_service.get(item_id) if item_id else None


def accept(message_id: int, title: str | None = None, text: str | None = None) -> Item | None:
    """Write the draft to the wiki as a note. Returns the entry, or None if
    there is nothing to write.

    Accepting twice updates the entry it already created instead of filling the
    wiki with copies — the button stays usable after a correction.
    """
    save_draft(message_id, title, text)
    meeting = draft(message_id)
    if not meeting or not (meeting.get("text") or "").strip():
        return None

    existing = accepted_item(message_id)
    if existing is not None:
        return items_service.update(existing.id, title=meeting["title"], notes=meeting["text"])

    with session() as s:
        message = s.get(ChatMessage, message_id)
        capture_id = message.capture_id if message is not None else None
    item = items_service.create(
        type=ItemType.NOTE,
        title=meeting["title"],
        notes=meeting["text"],
        source_capture_id=capture_id,
    )
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is not None:
            summary = dict(message.summary_json)
            summary["accepted_item_id"] = item.id
            message.summary_json = summary
    return item
