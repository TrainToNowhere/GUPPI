"""A short summary of a long note, written in the background (task 1536).

The user, 2026-12-03: only long notes get one; at most four an hour, never all at once; the background finds the
notes without a summary (new ones, or ones whose text changed) by itself; narrow — two sentences. Shown in the
chat's found entries, the entry's head and the search. E161 had shown that a summary does not help the search
find a note; it is there for the reader, who sees in a second what a found note says.

The user, 2026-12-04: a new or changed note is summarised at once ("ohne zeitverlust"), on the phone through the cloud
API; the four an hour stay for the backlog of older notes, which only the desktop works through — its summaries reach
the phone with the mail sync.

A summary belongs to the title and notes it was written from (`summary_hash`); a changed note hides it until the
background has written a new one. Writing it is bookkeeping, not a change of the entry (models.BOOKKEEPING_COLUMNS).
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
from datetime import datetime, timedelta

from sqlalchemy import func, select

from guppi.db.engine import session
from guppi.db.models import Capture, CaptureStatus, Item, ItemType
from guppi.llm import colibri_sleep, prompts
from guppi.llm.openrouter import EngineUnreachable
from guppi.llm.schemas import NoteSummary

log = logging.getLogger(__name__)

MIN_NOTES = 600  # characters; below that the title and the first lines say it already
SUMMARY_CHARS = 240
PER_HOUR = 4
GAP = timedelta(hours=1) / PER_HOUR  # for the backlog
FRESH = timedelta(days=1)  # a note made or changed within this is written at once
NOTES_READ = 6000  # characters of a note the model reads; the head of a long note carries most of it
BUSY = (CaptureStatus.PENDING, CaptureStatus.PROCESSING, CaptureStatus.TRANSCRIBING)


def _hash(item: Item) -> str:
    return hashlib.sha256(f"{item.title}\x1e{item.notes or ''}".encode("utf-8")).hexdigest()


def narrow(text: str) -> str:
    """At most SUMMARY_CHARS, ended at a sentence — or at a word with "…" when one sentence is longer. A plain cut
    ended 1 of the first 8 real summaries inside a word (2026-12-03)."""
    text = " ".join(text.split())
    if len(text) < SUMMARY_CHARS or (len(text) == SUMMARY_CHARS and text.endswith((".", "!", "?", "…"))):
        return text  # exactly SUMMARY_CHARS without an end is one stored before narrow() — cut by length
    head = text[:SUMMARY_CHARS]
    ends = [match.end() for match in re.finditer(r"[.!?](?=\s|$)", head)]
    if ends:
        return head[: ends[-1]]
    return text[: SUMMARY_CHARS - 2].rsplit(" ", 1)[0].rstrip(",;:") + " …"


def fresh(item: Item) -> str | None:
    """The summary while it still matches the note; None otherwise."""
    if not item.summary or item.summary_hash != _hash(item):
        return None
    return narrow(item.summary)  # a summary stored before narrow() was cut by length alone


def shown(item: Item) -> str | None:
    """The summary a reader may see: the last one, also after the note changed (the user, 2026-12-05).

    Hiding it threw away a written summary for as long as the background needed for the next one, on the desktop the
    whole backlog. `stale()` says whether it was written from the text the note has now.
    """
    return narrow(item.summary) if item.summary else None


def stale(item: Item) -> bool:
    """Whether the shown summary came from another text than the note has now."""
    return bool(item.summary) and item.summary_hash != _hash(item)


def wanted(item: Item) -> bool:
    """Whether the entry is one that gets a summary: an unarchived note longer than MIN_NOTES (as `pending`)."""
    return item.type == ItemType.NOTE and item.archived_at is None and len(item.notes or "") > MIN_NOTES


def pending(limit: int | None = None) -> list[Item]:
    """Long notes without a current summary: never tried first, then the newest."""
    with session() as s:
        rows = s.scalars(
            select(Item)
            .where(
                Item.type == ItemType.NOTE,
                Item.archived_at.is_(None),
                func.length(Item.notes) > MIN_NOTES,
            )
            .order_by(Item.summary_at.is_not(None), Item.summary_at, Item.updated_at.desc())
        ).all()
        stale = [item for item in rows if item.summary_hash != _hash(item)]
    return stale[:limit] if limit is not None else stale


def _busy() -> bool:
    with session() as s:
        return bool(s.scalar(select(func.count()).select_from(Capture).where(Capture.status.in_(BUSY))))


def _last_written() -> datetime | None:
    with session() as s:
        return s.scalar(select(func.max(Item.summary_at)))


def _fresh(item: Item, now: datetime) -> bool:
    """Made or changed within a day, and not tried since: one attempt at once — a failure waits for the backlog."""
    changed = item.updated_at or item.created_at
    return (
        changed is not None
        and now - changed <= FRESH
        and (item.summary_at is None or item.summary_at < changed)
    )


def write_one(client, model, now: datetime | None = None, backlog: bool = True) -> int | None:
    """Summarize the next waiting note when no capture waits; its id, or None.

    A new or changed note goes first and at once; the backlog (`backlog`, the desktop) one per GAP.
    A failure (a lost card, a broken answer) still counts as the turn: the note is tried again after the others.
    A model that is not there (EngineUnreachable: loading, offline) is no failure: nothing was asked, the note waits.
    `model` is a name or a function that gives one — asked only when a note is due, since without a setting it is
    a question to the server.
    """
    now = now or datetime.now()
    if _busy():
        return None
    waiting = pending()
    fresh = [item for item in waiting if _fresh(item, now)]
    if fresh:
        item = max(fresh, key=lambda row: row.updated_at or row.created_at)
    else:
        last = _last_written()
        if not backlog or not waiting or (last is not None and now - last < GAP):
            return None
        item = waiting[0]
    text = f"Title: {item.title}\n\nNote:\n{prompts.external_notes(item, (item.notes or '')[:NOTES_READ])}"
    summary: str | None = None
    # The backlog is nobody's wait: it uses colibri while it is awake and never wakes it (#1733). A fresh note does.
    quiet = colibri_sleep.background() if not fresh else contextlib.nullcontext()
    try:
        with quiet:
            if callable(model):
                model = model()
            answer = client.structured("note_summary", prompts.load("note_summary"), text, NoteSummary, model)
        summary = narrow(answer.summary) or None
    except EngineUnreachable as error:
        # Nothing answered (colibri still loading, no network): no call was made or paid for, so it is no attempt.
        # The note keeps its turn and is asked for again at the next round.
        # The backlog waits out a sleeping colibri for hours (#1733): a line a minute would fill the log.
        log.log(logging.INFO if fresh else logging.DEBUG, "summary of entry %s waits for the model: %s", item.id, error)
        return None
    except Exception:  # noqa: BLE001 — a summary is a convenience; the next note gets its turn
        log.warning("summary of entry %s failed", item.id, exc_info=True)
    with session() as s:
        row = s.get(Item, item.id)
        row.summary = summary
        row.summary_hash = _hash(row) if summary else None
        row.summary_at = now
        s.commit()
    return item.id if summary else None
