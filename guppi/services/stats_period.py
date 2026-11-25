"""The period-based statistics payload: one window, two tabs.

`entries` answers what the user did with their entries in the window, `ai`
what the models did and cost. Both read the same window so the page can switch
period without the two tabs disagreeing.

Costs are never estimated: the AI tab sums `InferenceLog.cost_usd` and reports
`None` for a group in which no row carries one.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import InferenceLog, Item, ItemEvent, ItemType
from guppi.services import agenda, recurrence

PERIODS = ("7d", "30d", "90d", "year")
DEFAULT_PERIOD = "30d"
_DAYS = {"7d": 7, "30d": 30, "90d": 90}
LOG_LIMIT = 14
RECENT_LIMIT = 10
# Types that can be ticked off (user rule 2026-11-19); only these are ever
# "open" (not ticked) or "overdue" (not ticked and past their due date).
CLOSABLE = (ItemType.TASK, ItemType.GOAL, ItemType.SHOPPING_ITEM, ItemType.IDEA)


class InvalidPeriod(ValueError):
    pass


@dataclass(frozen=True)
class Window:
    key: str
    start: datetime  # midnight of the first day
    end: datetime  # midnight after the last day (exclusive)
    prev_start: datetime  # start of the equally long period before


def window(period: str, now: datetime | None = None) -> Window:
    if period not in PERIODS:
        raise InvalidPeriod(period)
    now = now or datetime.now()
    end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    if period == "year":
        start = datetime(now.year, 1, 1)
    else:
        start = end - timedelta(days=_DAYS[period])
    return Window(period, start, end, start - (end - start))


def bucket_starts(win: Window) -> list[datetime]:
    """7d: one per day. 30d/90d: 7-day steps from the start. year: ISO weeks."""
    starts: list[datetime] = []
    current = win.start
    while current < win.end:
        starts.append(current)
        if win.key == "7d":
            current += timedelta(days=1)
        elif win.key == "year":
            current += timedelta(days=7 - current.weekday())
        else:
            current += timedelta(days=7)
    return starts


def bucket_bounds(win: Window) -> list[tuple[datetime, datetime]]:
    starts = bucket_starts(win)
    return list(zip(starts, starts[1:] + [win.end]))


def bucket_label(win: Window, start: datetime) -> str:
    # Language-neutral: the UI can still format `start` itself.
    if win.key == "7d":
        return start.date().isoformat()
    return f"W{start.isocalendar().week:02d}"


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _cost(values) -> float | None:
    known = [v for v in values if v is not None]
    return round(sum(known), 6) if known else None


# --- entries -------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    type: ItemType
    created: datetime
    closed: datetime | None  # done_at of a done item
    done: bool
    archived: datetime | None
    due: datetime | None
    is_plan: bool = False  # a plan is a container: it never counts as open or overdue
    # Delivered by a subscription (calendar, Jira, Confluence): it arrived, it
    # was not captured — the same rule as the overview's "new today"
    # (agenda.today_entries). It still counts as closed, open and overdue.
    external: bool = False

    @property
    def captured(self) -> datetime | None:
        return None if self.external else self.created

    @property
    def countable(self) -> bool:
        return self.type in CLOSABLE and not self.is_plan

    def open_at(self, moment: datetime) -> bool:
        if self.created >= moment or (self.archived and self.archived < moment):
            return False
        return not self.done or (self.closed is not None and self.closed >= moment)

    def overdue_at(self, moment: datetime) -> bool:
        return (
            self.countable and self.due is not None and _overdue_from(self.due) < moment
            and self.open_at(moment)
        )


def _overdue_from(due: datetime) -> datetime:
    """A timed entry is overdue once its moment has passed; one without a time
    (stored as 00:00) is due all of its day — the overview's and the entry
    list's rule (webui dates.isOverdue, format.dueLabel)."""
    return due + timedelta(days=1) if due.time() == time(0, 0) else due


def _item_rows() -> list[_Row]:
    with session() as s:
        return [
            _Row(
                i.type, i.created_at, i.done_at, bool(i.done), i.archived_at, i.due_at, i.plan_kind is not None,
                bool(i.external_source),
            )
            for i in s.scalars(select(Item)).all()
            if not recurrence.is_exception(i)
        ]


def _between(value: datetime | None, start: datetime, end: datetime) -> bool:
    return value is not None and start <= value < end


def _lead_days(rows: list[_Row], win: Window) -> float | None:
    return _mean(
        [(r.closed - r.created).total_seconds() / 86400 for r in rows if _between(r.closed, win.start, win.end)]
    )


def _entry_kpis(rows: list[_Row], win: Window, now: datetime) -> dict:
    return {
        "created": sum(_between(r.captured, win.start, win.end) for r in rows),
        "created_prev": sum(_between(r.captured, win.prev_start, win.start) for r in rows),
        "closed": sum(_between(r.closed, win.start, win.end) for r in rows),
        "lead_days": _lead_days(rows, win),
        "overdue": sum(r.overdue_at(now) for r in rows),
        "open": sum(r.countable and r.open_at(now) and not r.archived for r in rows),
    }


def _entry_buckets(rows: list[_Row], win: Window, now: datetime) -> list[dict]:
    result = []
    for start, end in bucket_bounds(win):
        result.append(
            {
                "label": bucket_label(win, start),
                "start": start.isoformat(),
                "created": sum(_between(r.captured, start, end) for r in rows),
                "closed": sum(_between(r.closed, start, end) for r in rows),
                "lead_days": _mean(
                    [(r.closed - r.created).total_seconds() / 86400 for r in rows if _between(r.closed, start, end)]
                ),
                "overdue": sum(r.overdue_at(min(end, now)) for r in rows),
            }
        )
    return result


def _entry_types(rows: list[_Row], win: Window, now: datetime) -> list[dict]:
    result = []
    for kind in ItemType:
        mine = [r for r in rows if r.type == kind]
        created = [r for r in mine if _between(r.captured, win.start, win.end)]
        if not created:
            continue
        result.append(
            {
                "type": kind.value,
                "total": len(created),
                "open": sum(r.countable and r.open_at(now) for r in created),
                "lead_days": _lead_days(mine, win),
            }
        )
    return sorted(result, key=lambda row: row["total"], reverse=True)


def _entry_fate(rows: list[_Row], win: Window) -> dict:
    """What became of what was meant: the closable entries captured in each
    bucket, by what happened to them since — done, still open, or put away
    undone ("let go"). A done entry archived later still counts as done.

    `kept` is the share done over the whole period, or None without any
    intention in it. It is not a score: an idea let go on purpose is a
    decision, not a failure — the chart shows the proportions, nothing more.
    """
    buckets = []
    for start, end in bucket_bounds(win):
        cohort = [r for r in rows if r.countable and _between(r.captured, start, end)]
        done = sum(r.done for r in cohort)
        let_go = sum(not r.done and r.archived is not None for r in cohort)
        buckets.append(
            {
                "label": bucket_label(win, start),
                "start": start.isoformat(),
                "done": done,
                "open": len(cohort) - done - let_go,
                "let_go": let_go,
            }
        )
    total = sum(b["done"] + b["open"] + b["let_go"] for b in buckets)
    kept = round(sum(b["done"] for b in buckets) / total, 4) if total else None
    return {"buckets": buckets, "kept": kept}


# A span longer than this is a block in the calendar, not a meeting (a trip, a
# holiday entered with times) and would drown the weeks around it.
MAX_APPOINTMENT_HOURS = 12


def _appointment_hours(win: Window) -> list[dict]:
    """Time bound in appointments, per bucket: the hours of every timed
    appointment that starts in it, series expanded (agenda.appointment_spans,
    the calendar's own answer). All-day entries and entries without an end
    have no length. A subscribed calendar counts here — unlike in "captured",
    its meetings are real time."""
    spans = [
        (begin, (finish - begin).total_seconds() / 3600)
        for item, begin, finish, _ in agenda.appointment_spans(win.start, win.end)
        if finish is not None and not item.all_day
        and 0 < (finish - begin).total_seconds() <= MAX_APPOINTMENT_HOURS * 3600
    ]
    return [
        {
            "label": bucket_label(win, start),
            "start": start.isoformat(),
            "hours": round(sum(hours for begin, hours in spans if _between(begin, start, end)), 2),
        }
        for start, end in bucket_bounds(win)
    ]


def _heatmap(rows: list[_Row], events: list[ItemEvent], win: Window) -> list[dict]:
    """Activity per day: entries captured, entries closed, and changes to an
    entry the log knows of. Not the summaries of automatic runs (item-less
    events): on a real database 179 of 184 events were sync runs, and the map
    showed when the sync ran, not when the user was at work.

    A closed entry from a subscription counts on purpose: the syncs archive
    what was closed elsewhere and never tick anything off (ics_sync,
    atlassian_sync), so "done" here was done by the user here."""
    moments = [r.captured for r in rows] + [r.closed for r in rows]
    moments += [e.at for e in events if e.item_id is not None]
    per_day = Counter(m.date() for m in moments if _between(m, win.start, win.end))
    days = (win.end - win.start).days
    return [
        {"date": (win.start + timedelta(days=i)).date().isoformat(), "count": per_day[(win.start + timedelta(days=i)).date()]}
        for i in range(days)
    ]


def _event_log(events: list[ItemEvent]) -> list[dict]:
    latest = sorted(events, key=lambda e: (e.at, e.id), reverse=True)[:LOG_LIMIT]
    ids = {e.item_id for e in latest if e.item_id is not None}
    with session() as s:
        kinds = {i.id: i.type.value for i in s.scalars(select(Item).where(Item.id.in_(ids))).all()} if ids else {}
    return [
        {
            "at": e.at.isoformat(timespec="minutes"),
            "kind": e.kind,
            "title": e.title,
            "item_id": e.item_id,
            "type": kinds.get(e.item_id),
        }
        for e in latest
    ]


def entries(win: Window, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    # A plan is a container (user decision 2026-11-19): only its steps count.
    rows = [r for r in _item_rows() if not r.is_plan]
    with session() as s:
        events = list(s.scalars(select(ItemEvent)).all())
        s.expunge_all()
    return {
        "kpis": _entry_kpis(rows, win, now),
        "buckets": _entry_buckets(rows, win, now),
        "types": _entry_types(rows, win, now),
        "fate": _entry_fate(rows, win),
        "heatmap": _heatmap(rows, events, win),
        "appointment_hours": _appointment_hours(win),
        "log": _event_log(events),
    }


# --- AI ------------------------------------------------------------------


@dataclass(frozen=True)
class _Call:
    at: datetime
    feature: str
    model: str
    duration_ms: int
    prompt: int
    output: int
    retries: int
    cost: float | None
    prompt_ms: int | None = None
    generation_ms: int | None = None


def _calls(win: Window) -> list[_Call]:
    with session() as s:
        return [
            _Call(
                r.created_at, r.feature, r.model, int(r.duration_ms or 0), int(r.prompt_tokens or 0),
                int(r.output_tokens or 0), int(r.validation_retries or 0), r.cost_usd,
                r.prompt_ms, r.generation_ms,
            )
            for r in s.scalars(select(InferenceLog).where(InferenceLog.created_at >= win.start)).all()
        ]


def _avg_ms(calls: list[_Call]) -> float | None:
    return round(sum(c.duration_ms for c in calls) / len(calls), 1) if calls else None


def _tokens_per_s(calls: list[_Call]) -> float | None:
    """Output tokens over the whole time of the calls that produced any: the
    ratio of the sums, so a short call does not weigh like a long one.

    The whole time is all the log knows — loading the model and reading the
    prompt are in it — so this is the speed a caller waits for, not the
    engine's pure generation speed. None when there is nothing to divide.
    """
    timed = [c for c in calls if c.output > 0 and c.duration_ms > 0]
    if not timed:
        return None
    return round(sum(c.output for c in timed) / (sum(c.duration_ms for c in timed) / 1000), 1)


def _phase_rate(calls: list[_Call], tokens, ms) -> float | None:
    """Tokens per second of one phase, over the calls where it was measured
    (Ollama, colibri) — a ratio of sums, like the whole speed above."""
    timed = [c for c in calls if (ms(c) or 0) > 0 and tokens(c) > 0]
    if not timed:
        return None
    return round(sum(tokens(c) for c in timed) / (sum(ms(c) for c in timed) / 1000), 1)


def _phases(calls: list[_Call]) -> dict:
    """pp/s (reading the prompt) and tg/s (writing the answer)."""
    return {
        "prompt_per_s": _phase_rate(calls, lambda c: c.prompt, lambda c: c.prompt_ms),
        "generation_per_s": _phase_rate(calls, lambda c: c.output, lambda c: c.generation_ms),
    }


def _group(calls: list[_Call], key) -> dict[str, list[_Call]]:
    groups: dict[str, list[_Call]] = defaultdict(list)
    for call in calls:
        groups[key(call)].append(call)
    return dict(sorted(groups.items(), key=lambda kv: len(kv[1]), reverse=True))


def _ai_kpis(calls: list[_Call]) -> dict:
    return {
        "calls": len(calls),
        "prompt_tokens": sum(c.prompt for c in calls),
        "output_tokens": sum(c.output for c in calls),
        "avg_ms": _avg_ms(calls),
        "retries": sum(c.retries for c in calls),
        "cost": _cost(c.cost for c in calls),
    }


def _ai_buckets(calls: list[_Call], win: Window) -> list[dict]:
    result = []
    for start, end in bucket_bounds(win):
        inside = [c for c in calls if start <= c.at < end]
        counts = Counter(c.model for c in inside)
        # Only calls with a known cost count; a model without one is left out.
        spent: dict[str, float] = defaultdict(float)
        for c in inside:
            if c.cost is not None:
                spent[c.model] += c.cost
        result.append({
            "label": bucket_label(win, start),
            "start": start.isoformat(),
            # What the four tiles above the charts draw as a line.
            "calls": len(inside),
            "tokens": sum(c.prompt + c.output for c in inside),
            "avg_ms": _avg_ms(inside),
            "cost": _cost(c.cost for c in inside),
            "by_model": dict(counts),
            "cost_by_model": {model: round(value, 6) for model, value in spent.items()},
        })
    return result


def _ai_models(calls: list[_Call]) -> list[dict]:
    return [
        {
            "model": model,
            "calls": len(group),
            "prompt_tokens": sum(c.prompt for c in group),
            "output_tokens": sum(c.output for c in group),
            "avg_ms": _avg_ms(group),
            "tokens_per_s": _tokens_per_s(group),
            **_phases(group),
            "cost": _cost(c.cost for c in group),
            "share": len(group) / len(calls),
        }
        for model, group in _group(calls, lambda c: c.model).items()
    ]


def _ai_features(calls: list[_Call]) -> list[dict]:
    return [
        {
            "feature": feature,
            "calls": len(group),
            "prompt_tokens": sum(c.prompt for c in group),
            "output_tokens": sum(c.output for c in group),
            "avg_ms": _avg_ms(group),
            "tokens_per_s": _tokens_per_s(group),
            **_phases(group),
            "cost": _cost(c.cost for c in group),
        }
        for feature, group in _group(calls, lambda c: c.feature).items()
    ]


def _ai_recent(calls: list[_Call]) -> list[dict]:
    return [
        {
            "at": c.at.isoformat(timespec="minutes"),
            "feature": c.feature,
            "model": c.model,
            "tokens": c.prompt + c.output,
            "prompt_tokens": c.prompt,
            "output_tokens": c.output,
            "duration_ms": c.duration_ms,
            "tokens_per_s": _tokens_per_s([c]),
            **_phases([c]),
            "cost": c.cost,
        }
        for c in sorted(calls, key=lambda c: c.at, reverse=True)[:RECENT_LIMIT]
    ]


COSTS_LIMIT = 200  # bars the cost chart gets; a long window would send thousands


def _ai_costs(calls: list[_Call]) -> tuple[list[dict], bool]:
    """The latest calls with a known cost, oldest first: one bar per request.

    Returns the rows and whether older ones were cut off at COSTS_LIMIT.
    """
    priced = sorted((c for c in calls if c.cost is not None), key=lambda c: c.at)
    kept = priced[-COSTS_LIMIT:]
    rows = [
        {"at": c.at.isoformat(timespec="minutes"), "feature": c.feature, "model": c.model, "cost": c.cost}
        for c in kept
    ]
    return rows, len(priced) > len(kept)


def ai(win: Window, credits: dict | None) -> dict:
    calls = [c for c in _calls(win) if c.at < win.end]
    costs, costs_truncated = _ai_costs(calls)
    return {
        "kpis": _ai_kpis(calls),
        "buckets": _ai_buckets(calls, win),
        "features": _ai_features(calls),
        "models": _ai_models(calls),
        "recent": _ai_recent(calls),
        "costs": costs,
        "costs_truncated": costs_truncated,
        "credits": credits,
    }
