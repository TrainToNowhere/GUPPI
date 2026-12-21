"""AI drafts for plans: the model picks entries, the user decides.

A draft is queued by the web UI and picked up by the worker once no capture is
waiting. The model never writes work of its own: it chooses from the open,
unplanned entries (planner.candidates) by id and gives each a place in the plan
period. Its choices land as suggestions (see planner.add_suggestions), never as
plan steps. Ids and dates are validated here, in code: an id that was not
offered or was repeated is dropped, and a step that cannot be placed in the plan
period is clamped into it instead of being lost. A failed draft writes nothing.

Task 1639 (the user, 2026-12-09: the drafts were "einfach nicht gut genug"):
- the user's wish goes along (`PlanDraft.prompt`), and a revision adds a
  "Nachtrag" to it;
- each candidate carries its category, tags and summary (or the start of its
  notes) — a bike tour and a work ticket look different now;
- a shop's open items are one candidate, the errand (`shopping_list`);
- the model estimates minutes per step, which gives a timed step its start;
- a new draft sees the open suggestions as the current draft and replaces them;
- a draft may ask the cloud model, as an exception (`PlanDraft.use_cloud`),
  and falls back to the local one when that fails.
"""

from __future__ import annotations

import logging
import traceback
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import DraftStatus, Item, ItemType, PlanDraft, PlanSuggestion
from guppi.llm import openrouter, prompts, schemas
from guppi.llm.client import LlmClient
from guppi.pipeline import _model
from guppi.services import planner, settings, summaries

log = logging.getLogger(__name__)

# What a draft may read and write: the candidate list has to fit the model's
# context, and a runaway generation must not flood the plan.
MAX_CANDIDATES = 150
# The context lines of the message are capped too: a year plan with a daily
# series has hundreds of appointments, and an overflowing prompt fails the draft.
MAX_APPOINTMENT_LINES = 60
MAX_STEP_LINES = 50
MAX_STEPS = 50
# The start of a note when it has no summary yet, and the names an errand lists.
NOTE_CHARS = 120
ERRAND_NAMES = 8


class DraftBusy(planner.PlannerError):
    """The plan already has a draft waiting or running."""


def queue(plan_id: int, wish: str = "", revise: str = "", cloud: bool = False) -> PlanDraft:
    """Queue a draft. `wish`: what the user wants, in their words. `revise`: what to change in the last draft — added
    to that draft's wish as a "Nachtrag". `cloud`: ask the cloud model this time."""
    wish, revise = (wish or "").strip(), (revise or "").strip()
    if revise and not wish:
        previous = latest(plan_id)
        wish = (previous.prompt or "") if previous is not None else ""
    prompt = "\n".join(part for part in (wish, f"Nachtrag: {revise}" if revise else "") if part)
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
        draft = PlanDraft(plan_id=plan_id, prompt=prompt or None, use_cloud=bool(cloud))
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


def _row(step, lower: datetime, upper: datetime, shopping_list: str | None = None) -> dict:
    start = _moment(step.start_date, step.start_time, time(0, 0))
    end = _moment(step.end_date, step.end_time, time(23, 59))
    minutes = getattr(step, "minutes", None)
    if start is None and end is not None and _time(step.end_time) and minutes and minutes > 0:
        start = end - timedelta(minutes=minutes)  # a timed step the model only gave an end and a length
    start = min(max(start, lower), upper) if start else None
    end = min(max(end, lower), upper) if end else None
    if start and end and end < start:
        start = end
    return {"source_item_id": step.item, "start_at": start, "due_at": end, "shopping_list": shopping_list}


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


def _about(item: Item) -> str:
    """What the entry is about beyond its title: the summary, else the start of the notes."""
    text = summaries.shown(item) or _line(prompts.external_notes(item, item.notes or "") if item.notes else "")
    if not item.summary and len(text) > NOTE_CHARS:
        text = text[:NOTE_CHARS].rsplit(" ", 1)[0] + " …"
    return f" — {_line(text)}" if text else ""


def _candidate_line(item: Item) -> str:
    tags = ", ".join(item.tags or []) or "-"
    return (
        f"{item.id} | {item.type.value} | {item.priority.value if item.priority else '-'} | {_day(item.due_at)}"
        f" | {_day(item.created_at)} | {_line(item.category or '') or '-'} | {tags} | {_title(item)}{_about(item)}"
    )


def _errand_line(name: str, rows: list[Item]) -> str:
    """One line for a shop's open items; the id is the first item's."""
    names = ", ".join(_line(row.title) for row in rows[:ERRAND_NAMES]) + (" …" if len(rows) > ERRAND_NAMES else "")
    due = min((row.due_at for row in rows if row.due_at), default=None)
    return (
        f"{rows[0].id} | SHOPPING_LIST | - | {_day(due)} | {_day(min(row.created_at for row in rows))}"
        f" | {_line(name)} | - | {_line(name)} ({len(rows)}: {names})"
    )


def _offers(found: list[Item]) -> tuple[list[str], dict[int, str]]:
    """The candidate lines in sort order, a shop's items folded into one errand at the place of its first item; and
    the errands' ids with their shop."""
    lists: dict[str, list[Item]] = {}
    for item in found:
        if item.type is ItemType.SHOPPING_ITEM:
            lists.setdefault(planner.shopping_list_of(item), []).append(item)
    lines: list[str] = []
    errands: dict[int, str] = {}
    for item in found:
        if item.type is not ItemType.SHOPPING_ITEM:
            lines.append(_candidate_line(item))
            continue
        name = planner.shopping_list_of(item)
        if lists[name][0] is item:
            lines.append(_errand_line(name, lists[name]))
            errands[item.id] = name
    return lines, errands


def _message(
    plan: Item,
    entries: list[Item],
    appointments: list[dict],
    found: list[Item],
    now: datetime,
    wish: str | None = None,
    current: list[PlanSuggestion] | None = None,
) -> str:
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
    candidates = "\n".join(_offers(found)[0])
    draft = _capped(
        [f"- {_line(row.title)} | {_stamp(row.start_at)} | {_stamp(row.due_at)}" for row in current or []],
        MAX_STEP_LINES,
        "suggestions",
    )
    return (
        f"{prompts.current_date_line(now)}\n\n"
        f"Plan kind: {planner.kind_for(plan.start_at, plan.due_at).value}\n"
        f"Plan period: {plan.start_at:%Y-%m-%d %H:%M} to {plan.due_at:%Y-%m-%d %H:%M}\n"
        f"Plan title: {plan.title}\n"
        f"Wish: {(wish or '').strip() or '(none)'}\n\n"
        f"Steps already in the plan:\n{steps}\n\n"
        f"Current draft:\n{draft}\n\n"
        f"Appointments (busy):\n{busy}\n\n"
        f"Candidates:\n{candidates}"
    )


def run(client: LlmClient, draft_id: int, now: datetime | None = None) -> int:
    """One model call for one draft; returns the number of suggestions written."""
    now = now or datetime.now()
    with session() as s:
        draft = s.get(PlanDraft, draft_id)
        plan_id, wish, use_cloud = draft.plan_id, draft.prompt, bool(draft.use_cloud)
    tree = planner.plan_tree(plan_id)
    if tree is None:
        raise planner.PlannerError("not a plan")
    plan = tree["plan"]
    # The open suggestions are the current draft: shown to the model, still candidates (it may keep them), and
    # replaced once the new draft is there.
    current = list(tree["suggestions"])
    # An entry due after the plan ends is not offered: the model picked such
    # entries despite the prompt. Overdue ones stay — doing them now is a plan.
    found = [c for c in planner.candidates() if c.due_at is None or c.due_at <= plan.due_at][:MAX_CANDIDATES]
    if not found:
        return 0
    lines, errands = _offers(found)
    offered = {int(line.split(" | ", 1)[0]) for line in lines}
    appointments = planner.appointments_between(plan.start_at, plan.due_at, now=now)
    user = _message(plan, [item for item, _depth in tree["entries"]], appointments, found, now, wish, current)
    schema = schemas.plan_draft_result(sorted(offered))
    result = _ask(client, prompts.load("plan_draft"), user, schema, use_cloud)
    rows: list[dict] = []
    for step in result.steps:
        if step.item in offered:
            offered.discard(step.item)  # each entry once
            rows.append(_row(step, plan.start_at, plan.due_at, errands.get(step.item)))
    for row in current:
        try:
            planner.reject_suggestion(row.id)
        except planner.PlannerError:
            pass  # accepted or dropped meanwhile
    return len(planner.add_suggestions(plan_id, rows[:MAX_STEPS]))


def _ask(client: LlmClient, system: str, user: str, schema, use_cloud: bool):
    """The cloud model when this draft asked for it and one is set up; the local model otherwise, and whenever the
    cloud fails — a draft must not be lost to a network or an empty account."""
    if use_cloud:
        model = (settings.get("openrouter_model") or "").strip()
        remote = openrouter.client_for_model(model)
        if remote is not None:
            try:
                return remote.structured("plan_draft", system, user, schema, model)
            except Exception as error:  # noqa: BLE001 — fall back, never lose the draft
                log.warning("plan draft: the cloud failed (%s: %s) — the local model drafts", type(error).__name__, error)
        else:
            log.info("plan draft: no cloud model set up — the local model drafts")
    return client.structured("plan_draft", system, user, schema, _model())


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
