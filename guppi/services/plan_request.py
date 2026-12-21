""""Plane mein Wochenende" — a plan and its draft from one sentence in the chat (#1639).

The user, 2026-12-09: the planner was not used "weil es eine relativ hohe hürde bedeutet". Making a plan took a
dialog (title, kind, start, end), then a button for the draft. Now one sentence does both: the period is read here,
without a model, the plan is made (or the one for the same period reused) and its draft queued, with the rest of the
sentence as the wish ("…: Samstag Radtour, Sonntag Haushalt").

The trigger is narrow on purpose, like services/focus.py: only a sentence that *opens* with the imperative "plane" /
"plan" followed by a period. "Wochenende planen" is a task and stays one; "plane den Umzug" names no period.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, PlanKind
from guppi.i18n import t
from guppi.services import plan_draft, planner

_REQUEST = re.compile(
    r"^\s*(?:bitte\s+)?(?:plane?|plan)\s+(?:mir\s+)?"
    r"(?:(?:mein(?:e[nm]?)?|das|den|die|diese[nms]?|my|this)\s+)?"
    r"(?P<next>(?:nächste[nms]?|kommende[nms]?|next)\s+)?"
    r"(?P<period>wochenende|woche|tag|heute|morgen|monat|weekend|week|day|today|tomorrow|month)\b"
    r"(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_PERIOD = {
    "wochenende": "weekend", "weekend": "weekend",
    "woche": "week", "week": "week",
    "tag": "today", "day": "today", "heute": "today", "today": "today",
    "morgen": "tomorrow", "tomorrow": "tomorrow",
    "monat": "month", "month": "month",
}
END_OF_DAY = time(23, 59)


@dataclass(frozen=True)
class PlanRequest:
    kind: PlanKind
    start: datetime
    end: datetime
    title: str
    wish: str


def _from_now(now: datetime) -> datetime:
    """The next full or half hour: a plan for the rest of today does not start in the past."""
    if now.minute % 30 == 0 and now.second == 0 and now.microsecond == 0:
        return now
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=30 * (now.minute // 30 + 1))


def _day_end(day: datetime) -> datetime:
    return datetime.combine(day.date(), END_OF_DAY)


def _midnight(day: datetime) -> datetime:
    return datetime.combine(day.date(), time())


def _period(period: str, upcoming: bool, now: datetime) -> tuple[PlanKind, datetime, datetime, str]:
    today = _midnight(now)
    if period == "weekend":
        saturday = today + timedelta(days=(5 - now.weekday()) % 7)
        if now.weekday() == 6 and not upcoming:
            saturday = today - timedelta(days=1)
        elif upcoming and now.weekday() == 5:
            saturday += timedelta(days=7)
        start = max(saturday, _from_now(now)) if saturday <= now else saturday
        sunday = saturday + timedelta(days=1)
        return PlanKind.WEEK, start, _day_end(sunday), t("plan_request.title.weekend", start=saturday, end=sunday)
    if period == "week":
        monday = today - timedelta(days=now.weekday())
        if upcoming or now.weekday() == 6:
            monday += timedelta(days=7)
        start = monday if monday > now else _from_now(now)
        sunday = monday + timedelta(days=6)
        return PlanKind.WEEK, start, _day_end(sunday), t("plan_request.title.week", start=monday, end=sunday)
    if period == "tomorrow" or (period == "today" and upcoming):
        day = today + timedelta(days=1)
        return PlanKind.DAY, day, _day_end(day), t("plan_request.title.day", day=day)
    if period == "today":
        return PlanKind.DAY, _from_now(now), _day_end(today), t("plan_request.title.day", day=today)
    # month
    first = today.replace(day=1)
    if upcoming:
        first = (first + timedelta(days=32)).replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    start = first if first > now else _from_now(now)
    return PlanKind.MONTH, start, _day_end(last), t("plan_request.title.month", month=first)


def parse(text: str, now: datetime | None = None) -> PlanRequest | None:
    """The plan a sentence asks for, or None when it asks for none."""
    match = _REQUEST.match(text or "")
    if match is None:
        return None
    rest = match["rest"]
    if re.match(r"^\s+(?:der|des|vom|von|of)\b", rest, re.IGNORECASE):
        return None  # "plane den Tag der offenen Tür": the period word names another thing
    now = now or datetime.now()
    kind, start, end, title = _period(_PERIOD[match["period"].lower()], bool(match["next"]), now)
    wish = re.sub(r"^[\s,:;.!–—-]+", "", rest).strip()
    return PlanRequest(kind=kind, start=start, end=end, title=title, wish=wish)


def _existing(request: PlanRequest) -> Item | None:
    """The live plan of the same kind that already covers this period's end — asked twice, planned once."""
    with session() as s:
        rows = s.scalars(
            select(Item).where(
                Item.plan_kind == request.kind,
                Item.archived_at.is_(None),
                Item.due_at == request.end,
            )
        ).all()
        return rows[0] if rows else None


def summary(request: PlanRequest) -> dict:
    """Make or reuse the plan, queue its draft; a chat message shaped like every other."""
    plan = _existing(request) or planner.create_plan(request.title, request.kind, request.start, request.end)
    try:
        plan_draft.queue(plan.id, wish=request.wish)
        answer = t("plan_request.queued", title=plan.title)
    except plan_draft.DraftBusy:
        answer = t("plan_request.busy", title=plan.title)
    return {"answer": answer, "created": [], "links_created": 0, "applied": [], "unresolved": [], "plan_id": plan.id}
