"""The wiki draft a recorded meeting produces: edit it, then accept it.

A MEETING capture is the only one whose result is a proposal rather than a
change (pipeline.process_meeting): the condensed page goes back into the chat,
the user corrects whatever the model misheard, and only `accept()` writes it —
as a note, which is what the wiki is made of.

The draft lives in the chat message it came with, so it survives a restart and
an edit is never lost to a refresh of the view.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from guppi.db.engine import session
from guppi.db.models import Capture, ChatMessage, Item, ItemType
from guppi.services import agenda
from guppi.services import items as items_service
from guppi.services import taxonomy


def draft(message_id: int) -> dict | None:
    """The stored draft of a message: {"title": ..., "text": ...}, or None."""
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return None
        return message.summary_json.get("meeting")


def save_draft(
    message_id: int,
    title: str | None = None,
    text: str | None = None,
    category: str | None = None,
    tags: list[str] | None = None,
) -> None:
    """Keep what the user has edited so far, without accepting it yet.

    Category and tags are part of the draft for the same reason the title is:
    the model picks the category and reads the topics, the calendar names the
    meeting — and the user knows better than all of them. What stands in the editor when the page is accepted
    is what the wiki entry gets.
    """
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
        if category is not None:
            meeting["category"] = category.strip()
        if tags is not None:
            meeting["tags"] = tags
        summary["meeting"] = meeting
        message.summary_json = summary  # reassigned: a JSON column tracks no in-place edits


# How far back an appointment may have started for the recording to still belong
# to it: a day, because an all-day entry sits at midnight and a 9 a.m. meeting is
# nine hours later. The overlap check below is what keeps this from matching too
# much.
APPOINTMENT_LOOKBACK = timedelta(days=1)


def appointment_during(start: datetime, end: datetime) -> Item | None:
    """The calendar appointment the recording falls into, if there is one.

    A meeting that was recorded because something stood in the calendar is
    that meeting — "Refinement", "Code-Review" — whatever topic a model reads
    from the transcript; its page is tagged with that name (apply_filing).

    What counts as "during": the appointment's block (its `end_at`, or an hour
    from its start when it has no end) overlaps the recorded span. An
    appointment that started before the recording did still matches — nobody
    presses record on the dot — and an all-day entry matches the day it is in,
    which is a good deal broader: it is therefore only taken when no timed
    appointment covers the recording.
    """
    if end <= start:
        return None
    candidates = [
        item
        for item in agenda.list_between(start - APPOINTMENT_LOOKBACK, end)
        if item.type is ItemType.APPOINTMENT
        and not item.archived_at
        and item.due_at is not None
    ]
    covering = [
        item for item in candidates if _appointment_end(item) >= start and item.due_at <= end
    ]
    if not covering:
        return None
    # The most specific match wins: a timed appointment beats an all-day one,
    # and among timed ones the one that began closest to the recording.
    return min(
        covering,
        key=lambda item: (
            item.all_day,
            abs((item.due_at - start).total_seconds()),
        ),
    )


def _appointment_end(item: Item) -> datetime:
    """When an appointment is over. An all-day entry covers its whole day."""
    if item.all_day:
        return item.due_at + timedelta(days=1)
    if item.end_at is not None and item.end_at > item.due_at:
        return item.end_at
    return item.due_at + timedelta(minutes=agenda.APPOINTMENT_MINUTES)


def recorded_window(capture: Capture | None) -> tuple[datetime, datetime] | None:
    """When the recording ran.

    A capture row is written once the audio is on disk — so `created_at` is the
    end of the recording and the audio's length says how far back it started.
    Without a length (a dictation, or a recording that was never measured) there
    is no window, and the calendar is not asked.
    """
    if capture is None or not capture.audio_seconds:
        return None
    end = capture.created_at or datetime.now()
    return end - timedelta(seconds=capture.audio_seconds), end


def apply_filing(summary: dict, capture: Capture | None = None) -> None:
    """Decide where the draft belongs, once, when it is made.

    Settled here rather than at accept time so that the editor can show it.
    The category is "Arbeit" when the recording fell into an appointment, else
    the model's pick from the category list, or none. The
    appointment the recording fell into names the meeting ("Refinement",
    "Code-Review") — that is a topic, so it is the first tag, where filtering
    by it finds every Refinement. What the editor shows is then what the page
    gets — a filing that changed under the user's eyes on the last click would
    be worse than no suggestion at all.
    """
    meeting = dict(summary.get("meeting") or {})
    if not meeting:
        return
    appointment = _appointment_name(capture)
    tags = taxonomy.ensure_tags(
        meeting.get("title") or "",
        [*([appointment] if appointment else []), *(meeting.get("tags") or [])],
        taxonomy.topics_from_markdown(meeting.get("text") or ""),
        known=agenda.known_tags(),
    )
    # A meeting in a calendar appointment is work (user wish #1461) — as long as
    # "Arbeit" is on the list; otherwise the model's pick stands.
    work = taxonomy.resolve_category(taxonomy.WORK_CATEGORY) if appointment else None
    meeting["category"] = work or taxonomy.resolve_category(meeting.get("category"))
    meeting["tags"] = tags
    summary["meeting"] = meeting


def _filing(meeting: dict) -> dict:
    """Where the page goes and what it is tagged with.

    The page's own sections are its topics, so they are tags whether or not the
    metadata call answered — the guarantee lives here, not in the model. At
    least one tag, always; a category from the list or none
    (services/taxonomy.py).
    """
    tags = taxonomy.ensure_tags(
        meeting.get("title") or "",
        meeting.get("tags") or [],
        # *No* topics added on top: the draft was built with them
        # (apply_filing), so what is in the field is what the user has seen —
        # and can take out again. A tag that creeps back after being deleted is
        # a field that lies.
        known=agenda.known_tags(),
    )
    return {
        # What the draft carries: the model's pick (apply_filing settled it
        # when the draft was made) and whatever the user chose in the editor
        # since. In the list's spelling; anything else, an emptied field
        # included, is no category — "Unsortiert" — not one made up here.
        "category": taxonomy.resolve_category(meeting.get("category")),
        "tags": tags,
    }


def _appointment_name(capture: Capture | None) -> str | None:
    """The name of the appointment the recording fell into, if there was one."""
    window = recorded_window(capture)
    if window is None:
        return None
    found = appointment_during(*window)
    title = (found.title if found is not None else "").strip()
    return title or None


def accepted_item(message_id: int) -> Item | None:
    """The wiki entry this draft was accepted into, if it was."""
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return None
        item_id = message.summary_json.get("accepted_item_id")
    return items_service.get(item_id) if item_id else None


def accept(
    message_id: int,
    title: str | None = None,
    text: str | None = None,
    category: str | None = None,
    tags: list[str] | None = None,
    automatic: bool = False,
) -> Item | None:
    """Write the draft to the wiki as a note. Returns the entry, or None if
    there is nothing to write.

    Accepting twice updates the entry it already created instead of filling the
    wiki with copies. The worker calls this with ``automatic=True`` as soon as
    the meeting page is ready; the flag is what makes the one-time editor jump
    and the one-time undo possible.
    """
    save_draft(message_id, title, text, category, tags)
    meeting = draft(message_id)
    if not meeting or not (meeting.get("text") or "").strip():
        return None

    filing = _filing(meeting)
    existing = accepted_item(message_id)
    if existing is not None:
        item = items_service.update(
            existing.id, title=meeting["title"], notes=meeting["text"], **filing
        )
    else:
        with session() as s:
            message = s.get(ChatMessage, message_id)
            capture_id = message.capture_id if message is not None else None
        item = items_service.create(
            type=ItemType.NOTE,
            title=meeting["title"],
            notes=meeting["text"],
            source_capture_id=capture_id,
            **filing,
        )
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is not None:
            summary = dict(message.summary_json)
            summary["accepted_item_id"] = item.id
            if automatic:
                summary["meeting_auto_saved"] = True
                summary["meeting_editor_opened"] = False
            message.summary_json = summary
    return item


def claim_editor_jump(message_id: int) -> int | None:
    """The item the first chat view of an automatically saved page should open.

    The flag is persisted, so refreshing the chat, restarting the app or opening
    the same meeting again later does not pull the user out of their work a
    second time. Only the first response after the worker saved the page carries
    the target.
    """
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return None
        summary = dict(message.summary_json)
        item_id = summary.get("accepted_item_id")
        if (
            not item_id
            or not summary.get("meeting_auto_saved")
            or summary.get("meeting_editor_opened")
            or summary.get("undone")
        ):
            return None
        summary["meeting_editor_opened"] = True
        message.summary_json = summary
        return int(item_id)
