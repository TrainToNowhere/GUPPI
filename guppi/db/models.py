"""SQLAlchemy models — schema per DESKTOP_PLAN.md §7.

Enums are stored as plain strings (VARCHAR + CHECK) so the DB stays readable
and migrations stay trivial. Timestamps are naive local time: this is a
single-user desktop app, all scheduling is in the user's local timezone.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy import event, inspect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.orm.attributes import flag_modified


class Base(DeclarativeBase):
    pass


class ItemType(str, enum.Enum):
    TASK = "TASK"
    IDEA = "IDEA"
    GOAL = "GOAL"
    APPOINTMENT = "APPOINTMENT"
    # A purchase, not a task: the Android app keeps shopping on its own page
    # with its own list names, and the sync already speaks the type. Desktop
    # used to fold it onto NOTE; it now has the PLANEN entry it belongs to.
    SHOPPING_ITEM = "SHOPPING_ITEM"
    NOTE = "NOTE"


class Priority(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class PlanKind(str, enum.Enum):
    """What a plan root covers: a period (day to year) or an open-ended project."""

    DAY = "DAY"
    WEEK = "WEEK"
    MONTH = "MONTH"
    YEAR = "YEAR"
    PROJECT = "PROJECT"


class DraftStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class CaptureMode(str, enum.Enum):
    CAPTURE = "CAPTURE"
    ASK = "ASK"
    REVIEW = "REVIEW"
    RESEARCH = "RESEARCH"
    # A recorded meeting: transcribed verbatim, then condensed into a wiki
    # draft the user edits and accepts. Creates nothing on its own.
    MEETING = "MEETING"


class CaptureStatus(str, enum.Enum):
    PENDING = "PENDING"
    # A recording is being transcribed: the capture row is already there — the
    # audio is on disk and playable — but the words are still arriving. The
    # worker does not touch it until this is over, which is why the transcript
    # has a state of its own instead of being "PROCESSING" like the model's
    # work: the two look the same in the chat and mean very different things.
    TRANSCRIBING = "TRANSCRIBING"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


def _str_enum(e: type[enum.Enum], length: int = 20) -> Enum:
    return Enum(e, native_enum=False, length=length, values_callable=lambda x: [m.value for m in x])


def _new_sync_id() -> str:
    """Cross-instance id of one chat entry — see services/mail_sync.py."""
    return uuid.uuid4().hex


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type: Mapped[ItemType] = mapped_column(_str_enum(ItemType), index=True)
    title: Mapped[str] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(200), index=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    due_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    # Appointments may run for a while; everything else only has a moment.
    end_at: Mapped[datetime | None] = mapped_column(DateTime)
    priority: Mapped[Priority | None] = mapped_column(_str_enum(Priority))
    recurrence: Mapped[str | None] = mapped_column(String(100))
    # ISO start times of occurrences edited or deleted individually. Keeping
    # the exceptions on the series makes them exportable and synchronisable.
    recurrence_exceptions: Mapped[list[str] | None] = mapped_column(JSON, default=list)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    # Set together with archived_at by a calendar or Jira sync that archived the
    # entry itself. Equal to archived_at: the sync may restore it when it
    # reappears; any later archive by the user changes archived_at and so makes
    # the two differ — that entry stays hidden.
    sync_archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_capture_id: Mapped[int | None] = mapped_column(ForeignKey("captures.id"))
    # Where the entry came from, when it was not typed here: an external
    # calendar's id for it ("ics", "outlook:<uid>@<occurrence>"). Local entries
    # leave both empty, and the pair is what makes a sync idempotent — the same
    # appointment pulled twice updates its row instead of filling the week with
    # copies. See services/ics_sync.py.
    external_source: Mapped[str | None] = mapped_column(String(40), index=True)
    external_id: Mapped[str | None] = mapped_column(String(255), index=True)
    # Cross-instance identity and the hash of the last state that was sent. The
    # hash is local bookkeeping: a change makes it differ, which is how the sync
    # finds entries that need an update mail.
    sync_id: Mapped[str | None] = mapped_column(String(64), default=_new_sync_id)
    sync_hash: Mapped[str | None] = mapped_column(String(64))
    # A short summary of a long note (services/summaries.py), written in the background at most four an hour;
    # shown in the chat's found entries, the entry's head and the search. `summary_hash` is the title and notes
    # it was written from: a changed note makes it differ, and a stale summary is never shown.
    summary: Mapped[str | None] = mapped_column(Text)
    summary_hash: Mapped[str | None] = mapped_column(String(64))
    summary_at: Mapped[datetime | None] = mapped_column(DateTime)
    # An imported appointment that lasts a day rather than an hour: the time of
    # day means nothing for it, and a calendar that draws it at 00:00 lies.
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    # The planner (services/planner.py): a plan is a GOAL with `plan_kind`, its
    # steps hang below it through `parent_id`. A step's bar runs from
    # `start_at` to `due_at`; a milestone has only `due_at`. All of these travel
    # over the mail sync since task 1799 — the phone runs the same planner, and
    # the parent link travels as a sync id (`mail_sync._wire_item`).
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("items.id", ondelete="SET NULL"), index=True
    )
    start_at: Mapped[datetime | None] = mapped_column(DateTime)
    plan_kind: Mapped[PlanKind | None] = mapped_column(_str_enum(PlanKind))
    is_milestone: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    # One row per external occurrence: pulling the same calendar twice must
    # update, not duplicate. The condition keeps locally created entries out of
    # it — their two NULLs would otherwise collide on the first repeat.
    __table_args__ = (
        Index(
            "ix_items_external",
            "external_source",
            "external_id",
            unique=True,
            sqlite_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "ix_items_sync_id",
            "sync_id",
            unique=True,
            sqlite_where=text("sync_id IS NOT NULL"),
        ),
    )


# Columns the app writes for its own bookkeeping: the hash the mail sync keeps
# of what it last sent, and when a reminder last fired. Writing them is no
# change to the entry, so `updated_at` must not move — otherwise the first
# sync run makes every entry "changed today" and no topic can fall asleep.
#
# The summary columns are written by the app about the entry, not by the user (task 1536): no change either.
#
# Deliberately not bookkeeping (review 2026-11-23): `snoozed_until` — "Später"
# is a decision the user made about the entry, and an entry waiting until then
# no longer counts as sleeping anyway (services/topics.py `_sleeps`);
# `sync_archived_at` — written together with `archived_at`, a real change.
BOOKKEEPING_COLUMNS = frozenset({"sync_hash", "reminded_at", "summary", "summary_hash", "summary_at"})


@event.listens_for(Item, "before_update")
def _keep_updated_at_for_bookkeeping(mapper, connection, target: Item) -> None:
    state = inspect(target)
    changed = {attr.key for attr in state.attrs if attr.history.has_changes()}
    if changed and changed <= BOOKKEEPING_COLUMNS:
        # Unchanged values are left out of the UPDATE, and then `onupdate`
        # fills in "now"; marked as modified, the old value is written back.
        flag_modified(target, "updated_at")


class PlanSuggestion(Base):
    """A step the model proposed for a plan, not yet an entry.

    It stays out of every list, reminder and sync until it is accepted; then
    `accepted_item_id` names the entry it became, so a child suggestion accepted
    later lands under that entry.
    """
    __tablename__ = "plan_suggestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    parent_suggestion_id: Mapped[int | None] = mapped_column(
        ForeignKey("plan_suggestions.id", ondelete="CASCADE")
    )
    accepted_item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    source_item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    start_at: Mapped[datetime | None] = mapped_column(DateTime)
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_milestone: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[Priority | None] = mapped_column(_str_enum(Priority))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    # The errand to this shop: one step for all its open items (#1639); `source_item_id` is one of them.
    shopping_list: Mapped[str | None] = mapped_column(String(200))


class PlanDraft(Base):
    """One request to the model to draft steps for a plan.

    Not a capture: captures are chat transcripts and travel over the mail sync;
    a draft belongs to neither. The worker picks PENDING rows up after the
    captures.
    """
    __tablename__ = "plan_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    # What the user wants from this draft, in their words, with any "Nachtrag" of a revision (#1639).
    prompt: Mapped[str | None] = mapped_column(Text)
    # Asked for the cloud model, as an exception (#1639); falls back to the local one.
    use_cloud: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[DraftStatus] = mapped_column(_str_enum(DraftStatus), default=DraftStatus.PENDING, index=True)
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)


class ItemEvent(Base):
    """A change to an existing entry — what the Verlauf needs beyond created/done.

    The history is otherwise derived from the item rows themselves; a rename or a
    reschedule leaves no trace there, so a synced change gets its own small row.
    """
    __tablename__ = "item_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    kind: Mapped[str] = mapped_column(String(20), default="changed")
    title: Mapped[str] = mapped_column(String(500))
    item_id: Mapped[int | None] = mapped_column(Integer)


class Capture(Base):
    __tablename__ = "captures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_text: Mapped[str] = mapped_column(Text)
    mode: Mapped[CaptureMode] = mapped_column(_str_enum(CaptureMode), default=CaptureMode.CAPTURE)
    status: Mapped[CaptureStatus] = mapped_column(
        _str_enum(CaptureStatus), default=CaptureStatus.PENDING, index=True
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # A recorded capture keeps its audio: the recording is what was said, the
    # transcript only what a model heard. Path is absolute, inside
    # paths.recordings_dir(); the length is stored so a bubble can show it
    # without opening the file.
    audio_path: Mapped[str | None] = mapped_column(String(1000))
    audio_seconds: Mapped[float | None] = mapped_column(Float)
    # Entries dragged into the input as context: [{"id", "type", "title"}].
    # The title is a snapshot, so the bubble can still name an entry that has
    # been deleted since.
    context_items: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Mail sync: a stable id shared with the instances the entry travels to, and
    # the outbox marker. NULL synced_at = still to be sent; imported entries are
    # stamped immediately so they are never echoed back.
    sync_id: Mapped[str | None] = mapped_column(String(64), default=_new_sync_id)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Whether the entries an imported turn reported were created here. Entries
    # imported before item sync existed can be repaired once on re-delivery.
    sync_items_imported: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        Index(
            "ix_captures_sync_id",
            "sync_id",
            unique=True,
            sqlite_where=text("sync_id IS NOT NULL"),
        ),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    capture_id: Mapped[int | None] = mapped_column(ForeignKey("captures.id"))
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class InferenceLog(Base):
    __tablename__ = "inference_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    feature: Mapped[str] = mapped_column(String(50), index=True)
    model: Mapped[str] = mapped_column(String(100))
    duration_ms: Mapped[int] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    validation_retries: Mapped[int] = mapped_column(Integer, default=0)
    # What the provider charged, in USD. None = unknown (local model, or a row
    # from before costs were recorded) - never an estimate.
    cost_usd: Mapped[float | None] = mapped_column(Float)
    # The two phases of an answer (llm/client.py): reading the prompt and
    # writing the answer, in milliseconds. None = not measured (OpenRouter, rows
    # from before 0018) — never derived from duration_ms.
    prompt_ms: Mapped[int | None] = mapped_column(Integer)
    generation_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)
