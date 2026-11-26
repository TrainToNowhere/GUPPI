"""Outbox operations: enqueue, chat history, manual retry, undo.

Undo of a capture is the ONLY place that deletes items for real (§5): created
entries are removed permanently, applied commands are reverted from their
stored before-values.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select

from guppi.db.engine import session
from guppi.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    Item,
)
from guppi.services import items as items_service
from guppi.services import screens as screens_service
from guppi.services import settings

log = logging.getLogger(__name__)

# Entries can be attached to a message as context (dragged from a list into the
# chat input). A handful at most: every one goes into the prompt with its notes,
# and a long wiki page fills a local model's window quickly.
MAX_CONTEXT_ITEMS = 5
# The modes that read an attachment. A review is about a period and a meeting
# about a conversation; an entry attached there would be ignored silently.
CONTEXT_MODES = frozenset({CaptureMode.CAPTURE, CaptureMode.ASK, CaptureMode.RESEARCH})


def context_snapshot(item_ids: list[int], mode: CaptureMode) -> list[dict] | None:
    """The attachment of a message as it is stored: id, type and title of each
    entry, in the order given, each once. ValueError for a mode that reads no
    attachment, too many entries, or an entry that is missing or archived."""
    ids = list(dict.fromkeys(item_ids))
    if not ids:
        return None
    if mode not in CONTEXT_MODES:
        raise ValueError(f"mode {mode.value} takes no attached entries")
    if len(ids) > MAX_CONTEXT_ITEMS:
        raise ValueError(f"at most {MAX_CONTEXT_ITEMS} attached entries")
    snapshot = []
    for item_id in ids:
        item = items_service.get(item_id)
        if item is None or item.archived_at is not None:
            raise ValueError(f"entry {item_id} does not exist")
        snapshot.append({"id": item.id, "type": item.type.value, "title": item.title})
    return snapshot


def context_entries(capture: Capture) -> list[Item]:
    """The attached entries as they are now, without the ones deleted since."""
    ids = [entry["id"] for entry in capture.context_items or []]
    if not ids:
        return []
    with session() as s:
        found = {
            item.id: item
            for item in s.scalars(select(Item).where(Item.id.in_(ids), Item.archived_at.is_(None)))
        }
    return [found[item_id] for item_id in ids if item_id in found]


def enqueue(
    raw_text: str,
    mode: CaptureMode = CaptureMode.CAPTURE,
    audio_path: str | None = None,
    audio_seconds: float | None = None,
    context_items: list[dict] | None = None,
) -> Capture:
    """Put an input into the outbox. A recorded capture also carries its audio,
    so the chat can play back what was actually said; a typed one may carry
    entries as context (context_snapshot)."""
    capture = Capture(
        raw_text=raw_text.strip(),
        mode=mode,
        status=CaptureStatus.PENDING,
        audio_path=audio_path,
        audio_seconds=audio_seconds,
        context_items=context_items,
    )
    with session() as s:
        s.add(capture)
        s.flush()
    return capture


def get(capture_id: int) -> Capture | None:
    with session() as s:
        return s.get(Capture, capture_id)


def start_recording(
    mode: CaptureMode,
    audio_path: str | None = None,
    audio_seconds: float | None = None,
    snapshots: list | None = None,
) -> Capture:
    """Put a recording into the chat before it has a single word.

    Transcription of a meeting takes minutes, and until now nothing existed to
    look at in that time — the recording sat in a temporary array and the bubble
    appeared when the last word was decoded. The audio is on disk as soon as
    this is called, so the bubble can show it (and play it) while the transcript
    is still being written. The status keeps the worker away: it only claims
    PENDING captures, and this one is not done being heard yet.
    """
    capture = Capture(
        raw_text="",
        mode=mode,
        status=CaptureStatus.TRANSCRIBING,
        audio_path=audio_path,
        audio_seconds=audio_seconds,
    )
    with session() as s:
        s.add(capture)
        s.flush()
    # Pictures of the shared screen, filed under the capture they belong to:
    # the files next to the audio, their text appended to the transcript when
    # the last word has been decoded (finish_transcript).
    if snapshots:
        screens_service.save(_screen_key(capture), snapshots)
    return capture


def _screen_key(capture: Capture) -> str:
    """The name a capture's screen pictures are filed under.

    The recording's own file name, not the capture's row id: ids are handed out
    again by a fresh database, and a picture of somebody else's meeting turning
    up in a new transcript is not a mistake worth risking for a shorter name.
    """
    if capture.audio_path:
        return Path(capture.audio_path).stem
    return f"capture-{capture.id}"


def finish_transcript(
    capture_id: int, text: str, audio_seconds: float | None = None
) -> bool:
    """The recording has been heard: keep the words and let the worker have it.

    PENDING, not PROCESSING: what happens next is the model's work (a meeting
    becomes a draft), and that is the status the outbox worker looks for.
    """
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is None:
            return False
        capture.raw_text = with_screens(_screen_key(capture), text.strip())
        if audio_seconds is not None:
            capture.audio_seconds = audio_seconds
        capture.status = CaptureStatus.PENDING
        return True


def with_screens(key: str, text: str) -> str:
    """The transcript, plus what was on the shared screen.

    After the spoken part rather than mixed into it: the turns are ordered by
    whisper's own timestamps, which say nothing about when a picture was taken,
    and inventing an interleaving would be a lie about the order. A separate
    block per snapshot — each with its clock time — keeps both readable and
    lets the condensing prompt tell speech from screen.
    """
    section = screens_service.section(key)
    if not section:
        return text
    return f"{text}\n\n{section}" if text else section


def fail_recording(capture_id: int, error: str) -> None:
    """The transcription itself broke.

    The bubble stays — the audio is on disk and still worth listening to — but
    it says what happened instead of showing "transcribing…" forever, waiting
    for a thread that is gone.
    """
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is None:
            return
        capture.status = CaptureStatus.FAILED
        capture.error_message = error
        capture.processed_at = datetime.now()


def discard_recording(capture_id: int) -> None:
    """Nothing usable came out of it — take the bubble and its audio away again.

    Deliberately not `delete()`: that refuses anything the user could still be
    waiting for, and a recording that turned out to be silence is exactly the
    case where waiting is over.
    """
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is not None:
            _forget(s, capture)


def message_for(capture_id: int) -> ChatMessage | None:
    """The answer stored for a capture, if it has one yet."""
    with session() as s:
        return s.scalars(
            select(ChatMessage).where(ChatMessage.capture_id == capture_id)
        ).first()


def ahead(capture_id: int) -> int:
    """How many captures the worker takes before this one: the pending and the
    processing ones with a lower id, in every mode — the queue is one."""
    with session() as s:
        return s.scalar(
            select(func.count(Capture.id)).where(
                Capture.id < capture_id,
                Capture.status.in_((CaptureStatus.PENDING, CaptureStatus.PROCESSING)),
            )
        ) or 0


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
    message.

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
        for capture in captures:
            _forget(s, capture)
    return len(captures)


def delete(capture_id: int) -> bool:
    """Remove one turn from the transcript: its input and its answer.

    The unit is the turn, not the single bubble: an answer without the question
    it belongs to cannot be read, and a question whose answer is gone silently
    asks again. Same rule as clearing the transcript — only the conversation
    goes, whatever the capture created is the user's data and stays. A capture
    still being worked on is refused, so the worker does not lose it mid-flight.
    """
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is None or capture.status not in (CaptureStatus.DONE, CaptureStatus.FAILED):
            return False
        _forget(s, capture)
    return True


def forget_media(capture_id: int) -> int:
    """Delete a capture's audio and screen pictures, keep its words.

    Called by the daily sweep (services/housekeeping.py) and by nothing else: a
    recording is a day old at that point, listened to if it was going to be. The
    capture row loses its `audio_path` so the chat stops offering a play button
    for a file that is gone; the transcript, the bubble and every item it
    created stay exactly as they are.

    Returns how many files were removed, so the sweep can count them.
    """
    with session() as s:
        capture = s.get(Capture, capture_id)
        if capture is None:
            return 0
        key = _screen_key(capture)
        audio = capture.audio_path
        pictures = screens_service.count(key) + (1 if screens_service.sidecar_of(key).exists() else 0)
        if not audio and not pictures:
            return 0
        capture.audio_path = None
    screens_service.forget(key)
    removed = pictures
    if audio:
        try:
            Path(audio).unlink(missing_ok=True)
            removed += 1
        except OSError:  # noqa: PERF203 — a locked file must not stop the sweep
            log.warning("could not remove recording %s", audio, exc_info=True)
    return removed


def _forget(s, capture: Capture) -> None:
    """Drop one capture, its answer and its recording from the transcript."""
    # Items keep their history but must stop pointing at a row that is gone.
    for item in s.scalars(select(Item).where(Item.source_capture_id == capture.id)).all():
        item.source_capture_id = None
    for message in s.scalars(
        select(ChatMessage).where(ChatMessage.capture_id == capture.id)
    ).all():
        s.delete(message)
    # A recording outlives nothing: with its bubble gone there is nothing left
    # that could play or re-transcribe it.
    _remove_audio(capture)
    s.delete(capture)


def _remove_audio(capture: Capture) -> None:
    # The screen pictures belong to the recording: with the bubble gone there
    # is nothing left they could document.
    screens_service.forget(_screen_key(capture))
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
        # A meeting page is created by the worker itself, not through the draft
        # editor any more. Undoing it must take that page away again.
        accepted_id = summary.get("accepted_item_id")
        if accepted_id:
            items_service.delete_permanently(accepted_id)
            summary.pop("accepted_item_id", None)
            summary["meeting_auto_saved"] = False
        for applied in summary.get("applied", []):
            item = s.get(Item, applied["item_id"])
            if item is None:
                continue
            before = applied.get("before", {})
            for field, value in before.items():
                if field in ("done_at", "due_at", "archived_at") and value is not None:
                    value = datetime.fromisoformat(value)
                if field == "priority" and value is not None:
                    from guppi.db.models import Priority

                    value = Priority(value)
                setattr(item, field, value)
            if applied["action"] == "COMPLETE" and "done" in before:
                item.done = before["done"]
            if applied["action"] == "DELETE":
                item.archived_at = None

        summary["undone"] = True
        message.summary_json = summary
        return True


def undo_entry(message_id: int, item_id: int) -> bool:
    """Remove one entry a message created, and keep the rest of the turn.

    The chat shows one bubble per created entry, each with its own remove
    button; removing all of them at once is what `undo` is for. The entry is
    deleted for real, like an undo. Returns False if the entry does not belong
    to that message (or is already gone).
    """
    with session() as s:
        message = s.get(ChatMessage, message_id)
        if message is None:
            return False
        summary = dict(message.summary_json)
        created = list(summary.get("created") or [])
        if not any(entry.get("id") == item_id for entry in created):
            return False
        items_service.delete_permanently(item_id)
        summary["created"] = [entry for entry in created if entry.get("id") != item_id]
        summary["uncategorised"] = [
            entry for entry in (summary.get("uncategorised") or []) if entry.get("id") != item_id
        ]
        message.summary_json = summary
        return True
