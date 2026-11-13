"""AI drafts for plans: the model proposes steps, the user decides.

A draft is queued by the web UI and picked up by the worker once no capture is
waiting. The model's steps land as suggestions (see planner.add_suggestions),
never as entries. Dates and parents are validated here, in code: the model
produces strings, and a step that cannot be placed in the plan period is
clamped into it instead of being lost. A failed draft writes nothing.
"""

from __future__ import annotations

import logging
import traceback
from datetime import date, datetime, time

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import DraftStatus, Item, PlanDraft, Priority
from guppi.llm import prompts
from guppi.llm.client import LlmClient
from guppi.llm.schemas import PlanDraftResult, PlanStep
from guppi.pipeline import _model
from guppi.services import planner

log = logging.getLogger(__name__)

# What a draft may write, however long the model talks: a runaway generation
# must not flood the plan or the database (SQLite does not enforce VARCHAR).
MAX_STEPS = 50
MAX_TITLE = 500
MAX_NOTES = 2000


class DraftBusy(planner.PlannerError):
    """The plan already has a draft waiting or running."""


def queue(plan_id: int, prompt: str) -> PlanDraft:
    prompt = (prompt or "").strip()
    if not prompt:
        raise planner.PlannerError("a draft needs a request")
    with session() as s:
        item = s.get(Item, plan_id)
        if item is None or item.plan_kind is None:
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
        draft = PlanDraft(plan_id=plan_id, prompt=prompt)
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


def _row(step: PlanStep, index: int, lower: datetime, upper: datetime) -> dict:
    start = _moment(step.start_date, step.start_time, time(0, 0))
    end = _moment(step.end_date, step.end_time, time(23, 59))
    start = min(max(start, lower), upper) if start else None
    end = min(max(end, lower), upper) if end else None
    if start and end and end < start:
        start = end
    parent = step.parent if step.parent is not None and 0 <= step.parent < index else None
    return {
        "title": (step.title or "")[:MAX_TITLE],
        "notes": step.notes[:MAX_NOTES] if step.notes else None,
        "start_at": start,
        "due_at": end,
        "is_milestone": step.milestone,
        "priority": Priority[step.priority] if step.priority else None,
        "parent_index": parent,
    }


def run(client: LlmClient, draft_id: int, now: datetime | None = None) -> int:
    """One model call for one draft; returns the number of suggestions written."""
    now = now or datetime.now()
    with session() as s:
        draft = s.get(PlanDraft, draft_id)
        prompt, plan_id = draft.prompt, draft.plan_id
    tree = planner.plan_tree(plan_id)
    if tree is None:
        raise planner.PlannerError("not a plan")
    plan = tree["plan"]
    # Open suggestions count as existing: a second draft must not propose them again.
    titles = [item.title for item, _depth in tree["entries"]] + [row.title for row in tree["suggestions"]]
    existing = "\n".join(f"- {title}" for title in titles) or "(none)"
    user = (
        f"{prompts.current_date_line(now)}\n\n"
        f"Plan kind: {plan.plan_kind.value}\n"
        f"Plan period: {plan.start_at:%Y-%m-%d %H:%M} to {plan.due_at:%Y-%m-%d %H:%M}\n"
        f"Plan title: {plan.title}\n"
        f"Existing steps:\n{existing}\n\n"
        f"Request: {prompt}"
    )
    result = client.structured("plan_draft", prompts.load("plan_draft"), user, PlanDraftResult, _model())
    rows = [_row(step, i, plan.start_at, plan.due_at) for i, step in enumerate(result.steps[:MAX_STEPS])]
    return len(planner.add_suggestions(plan_id, rows))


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
