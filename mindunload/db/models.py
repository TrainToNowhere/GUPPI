"""SQLAlchemy models — schema per DESKTOP_PLAN.md §7.

Enums are stored as plain strings (VARCHAR + CHECK) so the DB stays readable
and migrations stay trivial. Timestamps are naive local time: this is a
single-user desktop app, all scheduling is in the user's local timezone.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ItemType(str, enum.Enum):
    TASK = "TASK"
    IDEA = "IDEA"
    GOAL = "GOAL"
    APPOINTMENT = "APPOINTMENT"
    NOTE = "NOTE"


class Priority(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class LinkRelation(str, enum.Enum):
    RELATED = "RELATED"
    SAME_TOPIC = "SAME_TOPIC"
    DEPENDS_ON = "DEPENDS_ON"
    PART_OF = "PART_OF"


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
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


def _str_enum(e: type[enum.Enum], length: int = 20) -> Enum:
    return Enum(e, native_enum=False, length=length, values_callable=lambda x: [m.value for m in x])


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
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime)
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_capture_id: Mapped[int | None] = mapped_column(ForeignKey("captures.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class ItemLink(Base):
    __tablename__ = "item_links"

    a_id: Mapped[int] = mapped_column(ForeignKey("items.id"), primary_key=True)
    b_id: Mapped[int] = mapped_column(ForeignKey("items.id"), primary_key=True)
    relation: Mapped[LinkRelation] = mapped_column(_str_enum(LinkRelation), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)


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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)
