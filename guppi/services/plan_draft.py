"""AI drafts for plans: the model picks entries, the user decides.

A draft is queued by the web UI and picked up by the worker once no capture is
waiting. The model never writes work of its own: it chooses from the open,
unplanned entries (planner.candidates) by id and gives each a place in the plan
period. Its choices land as suggestions (see planner.add_suggestions), never as
plan steps. Ids and dates are validated here, in code: an id that was not
offered or was repeated is dropped, and a step that cannot be placed in the plan
period is clamped into it instead of being lost. A failed draft writes nothing.
"""

from __future__ import annotations

import logging
import traceback
from datetime import date, datetime, time

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import DraftStatus, Item, PlanDraft
from guppi.llm import prompts, schemas
from guppi.llm.client import LlmClient
from guppi.pipeline import _model
from guppi.services import planner

log = logging.getLogger(__name__)

# What a draft may read and write: the candidate list has to fit the model's
# context, and a runaway generation must not flood the plan.
MAX_CANDIDATES = 150
# The context lines of the message are capped too: a year plan with a daily
# series has hundreds of appointments, and an overflowing prompt fails the draft.
MAX_APPOINTMENT_LINES = 60
MAX_STEP_LINES = 50
MAX_STEPS = 50


class DraftBusy(planner.PlannerError):
    """The plan already has a draft waiting or running."""


def queue(plan_id: int) -> PlanDraft:
    with session() as s:
        item = s.get(Item, plan_id)
        # An archived plan takes no steps (see planner.attach), so it gets no draft.
        if item is None or item.plan_kind is None or item.archived_at is not None:
            raise planner.PlannerError("not a plan")
        # One at a time: a second request would draft the same steps again,
        # before the first one's suggestions are there to be left out.
        busy = s.scalar(
            select(PlanDraft.id).where(
                PlanDraft.plan_id == plan_id,
                PlanDraft.status.in_((DraftStatus.PENDING, DraftStatus.RUNNING)),
            )
        )
        if busy is not None:
            raise DraftBusy("a draft for this plan is already running")
        draft = PlanDraft(plan_id=plan_id)
        s.add(draft)
        s.flush()
        return draft


def latest(plan_id: int) -> PlanDraft | None:
    with session() as s:
        return s.scalars(
            select(PlanDraft).where(PlanDraft.plan_id == plan_id).order_by(PlanDraft.id.desc()).limit(1)
        ).first()


def claim_next() -> PlanDraft | None:
    with session() as s:
        draft = s.scalars(
            select(PlanDraft).where(PlanDraft.status == DraftStatus.PENDING).order_by(PlanDraft.id).limit(1)
        ).first()
        if draft is None:
            return None
        draft.status = DraftStatus.RUNNING
        draft.attempts += 1
        return draft


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _time(value: str | None) -> time | None:
    try:
        return time.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _moment(day: str | None, clock: str | None, default: time) -> datetime | None:
    parsed = _date(day)
    if parsed is None:
        return None
    return datetime.combine(parsed, _time(clock) or default)


def _row(step, lower: datetime, upper: datetime) -> dict:
    start = _moment(step.start_date, step.start_time, time(0, 0))
    end = _moment(step.end_date, step.end_time, time(23, 59))
    start = min(max(start, lower), upper) if start else None
    end = min(max(end, lower), upper) if end else None
    if start and end and end < start:
        start = end
    return {"source_item_id": step.item, "start_at": start, "due_at": end}


def _stamp(value: datetime | None) -> str:
    return f"{value:%Y-%m-%d %H:%M}" if value else "-"


def _day(value: datetime | None) -> str:
    return f"{value:%Y-%m-%d}" if value else "-"


def _line(text: str) -> str:
    return " ".join(text.split())


def _title(entry) -> str:
    """One line, and marked as data when the entry came from a subscription or Jira."""
    title = entry["title"] if isinstance(entry, dict) else entry.title
    return prompts.external_title(entry, _line(title))


def _capped(lines: list[str], limit: int, what: str) -> str:
    """The first `limit` lines and a note on how many were left out."""
    if not lines:
        return "(none)"
    rest = len(lines) - limit
    return "\n".join(lines[:limit] + ([f"(+{rest} more {what})"] if rest > 0 else []))


def _message(plan: Item, entries: list[Item], appointments: list[dict], found: list[Item], now: datetime) -> str:
    steps = _capped(
        [f"- {_title(e)} | {_stamp(e.start_at)} | {_stamp(e.due_at)}" for e in entries],
        MAX_STEP_LINES,
        "steps",
    )
    busy = _capped(
        [
            f"- {_title(a)} | {_day(a['start_at']) if a['all_day'] else _stamp(a['start_at'])}"
            f" | {_day(a['end_at'] or a['start_at']) if a['all_day'] else _stamp(a['end_at'] or a['start_at'])}"
            for a in appointments
        ],
        MAX_APPOINTMENT_LINES,
        "appointments",
    )
    candidates = "\n".join(
        f"{c.id} | {c.type.value} | {c.priority.value if c.priority else '-'} | {_day(c.due_at)}"
        f" | {_day(c.created_at)} | {_title(c)}"
        for c in found
    )
    return (
        f"{prompts.current_date_line(now)}\n\n"
        f"Plan kind: {plan.plan_kind.value}\n"
        f"Plan period: {plan.start_at:%Y-%m-%d %H:%M} to {plan.due_at:%Y-%m-%d %H:%M}\n"
        f"Plan title: {plan.title}\n"
        f"Steps already in the plan:\n{steps}\n\n"
        f"Appointments (busy):\n{busy}\n\n"
        f"Candidates:\n{candidates}"
    )


def run(client: LlmClient, draft_id: int, now: datetime | None = None) -> int:
    """One model call for one draft; returns the number of suggestions written."""
    now = now or datetime.now()
    with session() as s:
        plan_id = s.get(PlanDraft, draft_id).plan_id
    tree = planner.plan_tree(plan_id)
    if tree is None:
        raise planner.PlannerError("not a plan")
    plan = tree["plan"]
    # Open suggestions are not offered again: a second draft must not pick them twice.
    suggested = {row.source_item_id for row in tree["suggestions"]}
    # An entry due after the plan ends is not offered: the model picked such
    # entries despite the prompt. Overdue ones stay — doing them now is a plan.
    found = [
        c for c in planner.candidates()
        if c.id not in suggested and (c.due_at is None or c.due_at <= plan.due_at)
    ][:MAX_CANDIDATES]
    if not found:
        return 0
    appointments = planner.appointments_between(plan.start_at, plan.due_at, now=now)
    user = _message(plan, [item for item, _depth in tree["entries"]], appointments, found, now)
    schema = schemas.plan_draft_result([c.id for c in found])
    result = client.structured("plan_draft", prompts.load("plan_draft"), user, schema, _model())
    offered = {c.id for c in found}
    rows: list[dict] = []
    for step in result.steps:
        if step.item in offered:
            offered.discard(step.item)  # each entry once
            rows.append(_row(step, plan.start_at, plan.due_at))
    return len(planner.add_suggestions(plan_id, rows[:MAX_STEPS]))


def process_one(client: LlmClient) -> bool:
    """Run the next pending draft. Returns True if one was processed."""
    draft = claim_next()
    if draft is None:
        return False
    try:
        run(client, draft.id)
        status, error = DraftStatus.DONE, None
    except Exception as e:  # noqa: BLE001 — any failure must surface, not block the queue
        log.error("plan draft %s failed: %s", draft.id, traceback.format_exc())
        status, error = DraftStatus.FAILED, f"{type(e).__name__}: {e}"
    with session() as s:
        row = s.get(PlanDraft, draft.id)
        if row is None:
            return True  # the plan was deleted meanwhile and took its draft along
        row.status = status
        row.error_message = error
        row.processed_at = datetime.now()
    return True
