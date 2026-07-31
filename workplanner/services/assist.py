"""Morning briefing and day-plan generation (M4).

Both are freetext generations over app-fetched data. The briefing goes into a
desktop notification, so its prompt demands strictly plain text (lesson #7);
the day plan renders as Markdown on the Today dashboard.
"""

from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import ChatMessage, ItemType
from workplanner.llm import prompts
from workplanner.llm.client import LlmClient
from workplanner.services import agenda, settings


def _today_data(now: datetime) -> str:
    """Everything the briefing/day plan may talk about, each entry listed once.

    Sections are disjoint: an entry due today shows up under "due/overdue",
    never again under open tasks, goals or ideas.
    """
    start = datetime.combine(now.date(), time(0, 0))
    end = datetime.combine(now.date(), time(23, 59))
    appointments = [i for i in agenda.list_between(start, end) if i.type is ItemType.APPOINTMENT]

    tasks = agenda.open_items([ItemType.TASK], now)
    due = [i for i in tasks if i.due_at is not None and i.due_at <= end]
    seen = {i.id for i in due}

    backlog = [i for i in agenda.backlog(now, limit=5) if i.id not in seen]
    seen.update(i.id for i in backlog)

    upcoming = [i for i in tasks if i.id not in seen]
    goals = [i for i in agenda.open_items([ItemType.GOAL], now, limit=10) if i.id not in seen]
    seen.update(i.id for i in goals)
    ideas = [i for i in agenda.open_items([ItemType.IDEA], now, limit=10) if i.id not in seen]

    return (
        f"{prompts.current_date_line(now)}\n\n"
        f"Today's appointments:\n{agenda.format_items(appointments)}\n\n"
        f"Due/overdue tasks:\n{agenda.format_items(due)}\n\n"
        f"Other open tasks:\n{agenda.format_items(upcoming)}\n\n"
        f"Open goals:\n{agenda.format_items(goals)}\n\n"
        f"Ideas:\n{agenda.format_items(ideas)}\n\n"
        f"Backlog candidates:\n{agenda.format_items(backlog)}"
    )


def briefing_text(client: LlmClient, now: datetime | None = None) -> str:
    now = now or datetime.now()
    model = settings.get("model_quality") or settings.get("model_standard") or settings.DEFAULT_MODEL
    # Runs once a day in the background — worth letting the model think.
    return client.generate("briefing", prompts.load("briefing"), _today_data(now), model, think=True)


def day_plan_text(client: LlmClient, now: datetime | None = None) -> str:
    now = now or datetime.now()
    model = settings.get("model_standard") or settings.DEFAULT_MODEL
    return client.generate("day_plan", prompts.load("day_plan"), _today_data(now), model)


def briefing_is_due(now: datetime | None = None) -> bool:
    """True once per day from the configured briefing time onwards."""
    now = now or datetime.now()
    configured = settings.get("briefing_time") or "08:30"
    try:
        briefing_at = datetime.strptime(configured, "%H:%M").time()
    except ValueError:
        briefing_at = time(8, 30)
    if now.time() < briefing_at:
        return False
    return settings.get("briefing_last_date") != now.date().isoformat()


def store_briefing(text: str, now: datetime | None = None) -> None:
    """Mark today's briefing as sent and keep it visible on the Today dashboard."""
    now = now or datetime.now()
    settings.set("briefing_last_date", now.date().isoformat())
    with session() as s:
        s.add(ChatMessage(capture_id=None, summary_json={"answer": text, "kind": "briefing"}))


def latest_briefing() -> tuple[str, datetime] | None:
    """Most recent morning briefing (text, created_at) for the Today dashboard."""
    with session() as s:
        message = s.scalars(
            select(ChatMessage)
            .where(ChatMessage.capture_id.is_(None))
            .order_by(ChatMessage.created_at.desc())
            .limit(1)
        ).first()
    if message is None:
        return None
    summary = message.summary_json or {}
    if summary.get("kind") != "briefing" or not summary.get("answer"):
        return None
    return summary["answer"], message.created_at
