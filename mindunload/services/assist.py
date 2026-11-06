"""Morning briefing and day-plan generation (M4).

Both are freetext generations over app-fetched data. The briefing is structured
Markdown for the dashboard; the notification gets a plain-text rendering of the
same text. The day plan renders as Markdown too.

The briefing is deliberately not trimmed on the way in: a task, a capture or a
meeting that happened is data the user asked to see, not noise to be cut to fit
a sentence count. The output limit is the model's context window, not an
arbitrary number in this module.
"""

from __future__ import annotations

import re
from datetime import datetime, time, timedelta

from sqlalchemy import select

from mindunload.db.engine import session
from mindunload.db.models import Capture, ChatMessage, ItemType
from mindunload.llm import prompts
from mindunload.llm.prompts import format_date
from mindunload.llm.client import LlmClient, default_num_ctx
from mindunload.services import agenda, settings


def _today_data(now: datetime, focus: bool = False) -> str:
    """Everything the briefing/day plan may talk about, each entry listed once.

    Sections are disjoint: an entry due today shows up under "due/overdue",
    never again under open tasks, goals or ideas.

    `focus` is the briefing's narrower view: the day's appointments, what is
    due, and the goals the day could pay into. The rest — the open tasks
    without a date, the ideas, the backlog — is what made the briefing
    unreadable: most of it does not belong to today, and a list nobody reads
    is a list that is written every morning and thrown away. The day plan
    keeps the full view; it is the tool for the whole day.
    """
    start = datetime.combine(now.date(), time(0, 0))
    end = datetime.combine(now.date(), time(23, 59))
    appointments = [i for i in agenda.list_between(start, end) if i.type is ItemType.APPOINTMENT]

    tasks = agenda.open_items([ItemType.TASK], now, limit=None)
    due = [i for i in tasks if i.due_at is not None and i.due_at <= end]
    seen = {i.id for i in due}

    if focus:
        goals = agenda.open_items([ItemType.GOAL], now, limit=None)[:FOCUS_GOALS]
        return (
            f"{prompts.current_date_line(now)}\n\n"
            f"Today's appointments:\n{agenda.format_items(appointments)}\n\n"
            f"Due/overdue tasks:\n{agenda.format_items(due)}\n\n"
            f"Open goals:\n{agenda.format_items(goals)}"
        )

    backlog = [i for i in agenda.backlog(now, limit=None) if i.id not in seen]
    seen.update(i.id for i in backlog)

    upcoming = [i for i in tasks if i.id not in seen]
    goals = [i for i in agenda.open_items([ItemType.GOAL], now, limit=None) if i.id not in seen]
    seen.update(i.id for i in goals)
    ideas = [i for i in agenda.open_items([ItemType.IDEA], now, limit=None) if i.id not in seen]

    return (
        f"{prompts.current_date_line(now)}\n\n"
        f"Today's appointments:\n{agenda.format_items(appointments)}\n\n"
        f"Due/overdue tasks:\n{agenda.format_items(due)}\n\n"
        f"Other open tasks:\n{agenda.format_items(upcoming)}\n\n"
        f"Open goals:\n{agenda.format_items(goals)}\n\n"
        f"Ideas:\n{agenda.format_items(ideas)}\n\n"
        f"Backlog candidates:\n{agenda.format_items(backlog)}"
    )


# The review keeps every capture of yesterday, and its whole text: "what was
# said" is the material the look-back is about. For a model whose window is too
# small the local client asks for a wider one (see briefing_num_ctx); nothing
# is deliberately dropped here.

# ~3 characters per token is the pessimistic end for German, and the reserve is
# for a structured briefing with several sections.
CHARS_PER_TOKEN = 3
BRIEFING_ANSWER_TOKENS = 8192
MAX_BRIEFING_NUM_CTX = 32768

# How many goals the briefing may look at when it names the one the day pays
# into. Ten open goals are a list of wishes; two or three are a direction.
FOCUS_GOALS = 3


def briefing_num_ctx(data: str) -> int:
    """How much room this briefing input needs, up to what the app will ask for."""
    needed = len(data) // CHARS_PER_TOKEN + BRIEFING_ANSWER_TOKENS
    return max(default_num_ctx(), min(needed, MAX_BRIEFING_NUM_CTX))


def _captures_between(start: datetime, end: datetime) -> list[Capture]:
    with session() as s:
        return list(
            s.scalars(
                select(Capture)
                .where(Capture.created_at >= start, Capture.created_at <= end)
                .order_by(Capture.created_at)
            ).all()
        )

def _capture_essence(capture: Capture, message: ChatMessage | None) -> str:
    """One line for the look-back.

    A meeting is a wiki page with a title; everything else is what was said into
    the microphone — the text of the day is the material, not the answer the
    model gave about it.
    """
    summary = (message.summary_json or {}) if message is not None else {}
    draft = summary.get("meeting") or {}
    if draft.get("title"):
        return str(draft["title"]).strip()
    return " ".join((capture.raw_text or "").split())


def _captured_lines(start: datetime, end: datetime) -> str:
    captures = _captures_between(start, end)
    if not captures:
        return "(none)"
    with session() as s:
        rows = list(
            s.scalars(
                select(ChatMessage).where(
                    ChatMessage.capture_id.in_([c.id for c in captures])
                )
            ).all()
        )
    messages = {row.capture_id: row for row in rows}
    return "\n".join(
        f"- {capture.created_at:%H:%M} {capture.mode.value.lower()}: "
        f"{_capture_essence(capture, messages.get(capture.id))}"
        for capture in captures
    )


def _review_data(now: datetime) -> str:
    """Yesterday, for the look-back half of the briefing.

    Three disjoint views of the same day, because that is how a day's work
    reads: what was finished, what arrived, and what was said in the recordings.
    Entries added *and* finished yesterday appear under "finished" only — the
    same entry twice would read as two pieces of work.
    """
    day = now.date() - timedelta(days=1)
    start = datetime.combine(day, time(0, 0))
    end = datetime.combine(day, time(23, 59, 59))
    done = agenda.done_between(start, end)
    finished = {item.id for item in done}
    added = [item for item in agenda.created_between(start, end) if item.id not in finished]
    when = format_date(start)  # the weekday matters: "Sunday" is why Monday looks different
    return (
        f"Yesterday ({when}):\n\n"
        f"Finished yesterday:\n{agenda.format_items(done)}\n\n"
        f"Added yesterday:\n{agenda.format_items(added)}\n\n"
        f"Dictations, questions and meetings of the day:\n{_captured_lines(start, end)}"
    )


def _briefing_data(now: datetime) -> str:
    """The look-back and the look-ahead in one prompt: yesterday's work, then today's."""
    return f"{_review_data(now)}\n\n{_today_data(now, focus=True)}"


def briefing_text(client: LlmClient, now: datetime | None = None) -> str:
    now = now or datetime.now()
    model = settings.get("model_quality") or settings.get("model_standard") or settings.DEFAULT_MODEL
    data = _briefing_data(now)
    # Runs once a day in the background — worth letting the model think. The
    # context is sized from the data so the briefing can carry every entry the
    # day has, instead of the model silently dropping the end of a busy list.
    text = client.generate(
        "briefing",
        prompts.load("briefing"),
        data,
        model,
        think=True,
        num_ctx=briefing_num_ctx(data),
    )
    if not (text or "").strip():
        # An empty briefing is worse than none: it is stored, shown on the
        # dashboard and notified as a blank. Raising lets the caller retry
        # (the reminder loop has a few attempts) instead.
        raise RuntimeError("the model returned an empty briefing")
    return text


def plain_text(text: str) -> str:
    """The same briefing without Markdown, for the desktop notification.

    Headings become a colon-terminated line, bullets keep their bullet, and
    emphasis marks disappear. Nothing is shortened: the notification is a
    second rendering, not a summary.
    """
    lines: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            line = line.lstrip("#").strip().rstrip(":") + ":"
        elif line.startswith(("- ", "* ", "• ")):
            line = "• " + line[2:].strip()
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"(?<!\w)[*_](.+?)[*_](?!\w)", r"\1", line)
        lines.append(line)
    return "\n".join(lines)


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


def _latest_generated(kind: str) -> tuple[str, datetime] | None:
    """Newest stored text of one kind, ignoring the other generated panels."""
    with session() as s:
        messages = s.scalars(
            select(ChatMessage)
            .where(ChatMessage.capture_id.is_(None))
            .order_by(ChatMessage.created_at.desc())
        ).all()
    for message in messages:
        summary = message.summary_json or {}
        if summary.get("kind") == kind and summary.get("answer"):
            return summary["answer"], message.created_at
    return None


def latest_briefing() -> tuple[str, datetime] | None:
    """Most recent morning briefing (text, created_at) for the Today dashboard."""
    return _latest_generated("briefing")


def store_day_plan(text: str, now: datetime | None = None) -> datetime:
    """Keep the newest day plan; the dashboard loads it again after a restart."""
    now = now or datetime.now()
    with session() as s:
        message = ChatMessage(
            capture_id=None,
            summary_json={"answer": text, "kind": "day_plan"},
            created_at=now,
        )
        s.add(message)
        s.flush()
        return message.created_at


def latest_day_plan() -> tuple[str, datetime] | None:
    """Most recent day plan (text, created_at) for the Today dashboard."""
    return _latest_generated("day_plan")
