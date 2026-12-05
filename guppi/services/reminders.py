"""Desktop reminders for appointments and due tasks (Phase 1 core feature).

Plan tasks have a span: they also announce its start, next to the due date
that ends it.

Pure DB logic here (query + mark), so it is unit-testable; the notification
itself is a thin wrapper that degrades gracefully when desktop-notifier is
not installed. Notification text is plain text, never Markdown (lesson #7).

An entry can be announced several times: `reminder_leads` holds the minutes
before the due time at which a reminder fires — "60, 15, 0" is an hour before,
a quarter of an hour before, and at the time itself. Which of them have already
fired is read off `reminded_at` rather than stored per lead: a lead is due when
its threshold has passed *and* the last reminder went out before that
threshold. That also collapses a backlog into one notification — an app that
was closed all afternoon does not fire three banners for the same appointment.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import or_, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.i18n import t
from guppi.services import announce as announce_service
from guppi.services import recurrence
from guppi.services import settings

log = logging.getLogger(__name__)


# What a fresh install reminds with: a quarter of an hour of warning, and one
# at the time itself.
DEFAULT_LEADS = "15, 0"
MAX_LEAD_MINUTES = 7 * 24 * 60  # a week — beyond that it is not a reminder


def parse_leads(raw: str | None) -> list[int]:
    """Minutes-before from a written list: "60, 15, 0" → [60, 15, 0].

    Forgiving on purpose — this is typed into a text field. Anything that is
    not a plausible number of minutes is dropped rather than refused, and an
    empty result falls back to the default, because a settings screen must not
    be able to switch reminders off by way of a typo.
    """
    minutes = []
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            value = int(part)
        except ValueError:
            continue
        if 0 <= value <= MAX_LEAD_MINUTES:
            minutes.append(value)
    if not minutes:
        return parse_leads(DEFAULT_LEADS) if raw != DEFAULT_LEADS else [15, 0]
    return sorted(set(minutes), reverse=True)  # earliest warning first


def leads() -> list[int]:
    """The configured reminder times, earliest first."""
    return parse_leads(settings.get("reminder_leads"))


# How late a task's reminder may still come: the app was closed over night, the
# morning start announces what fell due. Older than this, the overdue tile says it.
TASK_LATE = timedelta(days=1)


def _over(item: Item, now: datetime) -> bool:
    """Whether the moment to remind has gone for good.

    An appointment that has ended announces nothing any more, and a task stops
    after a day. Without this every past entry that arrived later — 58
    appointments synced from the phone on 2026-11-01, 8 to 12 months old, and
    11 calendar mirrors on 2026-10-29 — fired a reminder at the next tick (E112).
    """
    if item.type is ItemType.APPOINTMENT:
        from guppi.services.agenda import APPOINTMENT_MINUTES

        if item.all_day:
            end = item.due_at + timedelta(days=1)
        elif item.end_at is not None and item.end_at > item.due_at:
            end = item.end_at
        else:
            end = item.due_at + timedelta(minutes=APPOINTMENT_MINUTES)
        return end <= now
    return item.due_at + TASK_LATE <= now


def _due_lead(item: Item, now: datetime, minutes: list[int]) -> int | None:
    """The lead this item is due for now, or None.

    The earliest passed threshold that the last reminder predates — several
    passed thresholds are one notification, not one each.
    """
    if _over(item, now):
        return None
    for lead in sorted(minutes):  # latest threshold first: report the newest one
        threshold = item.due_at - timedelta(minutes=lead)
        if threshold <= now and (item.reminded_at is None or item.reminded_at < threshold):
            return lead
    return None


def due_with_leads(now: datetime | None = None) -> list[tuple[Item, int]]:
    """Items whose reminder should fire now, each with the lead it fires for."""
    now = now or datetime.now()
    minutes = leads()
    with session() as s:
        rows = list(
            s.scalars(
                select(Item).where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.due_at.is_not(None),
                    Item.type.in_([ItemType.APPOINTMENT, ItemType.TASK]),
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
            ).all()
        )
    due = [(item, _due_lead(item, now, minutes)) for item in rows if not recurrence.is_exception(item)]
    return [(item, lead) for item, lead in due if lead is not None]


def due_for_start(now: datetime | None = None) -> list[Item]:
    """Plan tasks whose period starts now and that have not been announced yet.

    A step in a plan has a span, not just a due date; the overview's reminder
    loop announces both ends. The start is announced while the step is running
    (before its due date) and never after the end. `reminded_at` doubles as the
    mark for the start: once it is at or after `start_at`, the start is done.
    """
    now = now or datetime.now()
    with session() as s:
        rows = list(
            s.scalars(
                select(Item).where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.type == ItemType.TASK,
                    Item.parent_id.is_not(None),
                    Item.start_at.is_not(None),
                    Item.due_at.is_not(None),
                    Item.start_at < Item.due_at,
                    Item.start_at <= now,
                    Item.due_at > now,
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
            ).all()
        )
    return [
        item
        for item in rows
        if not recurrence.is_exception(item)
        and (item.reminded_at is None or item.reminded_at < item.start_at)
    ]


def mark_reminded(item_ids: list[int], now: datetime | None = None) -> None:
    now = now or datetime.now()
    with session() as s:
        for item in s.scalars(select(Item).where(Item.id.in_(item_ids))).all():
            item.reminded_at = now


def lead_label(minutes: int) -> str:
    """"in 15 min" / "in 1 h 30 min" — how much warning this reminder is."""
    if minutes < 60:
        return t("reminder.lead.minutes", n=minutes)
    hours, rest = divmod(minutes, 60)
    if rest == 0:
        return t("reminder.lead.hours", n=hours)
    return t("reminder.lead.hours_minutes", h=hours, n=rest)


def message_for(item: Item, lead: int = 0, at_start: bool = False) -> tuple[str, str]:
    """(title, body) for the notification — plain text only.

    With several reminder times the same banner arrives more than once, so the
    body says which one it is: "in 1 h" and "in 15 min" for the same
    appointment are different messages, not a repeat. A plan task's start says
    so; its due date is the end of its period.
    """
    if at_start:
        return t("reminder.task.start.title"), item.title
    prefix = f"{lead_label(lead)} · " if lead else ""
    if item.type == ItemType.APPOINTMENT:
        return t("reminder.appointment.title"), prefix + t(
            "reminder.appointment.body", time=item.due_at.strftime("%H:%M"), title=item.title
        )
    title = t("reminder.task.end.title") if item.parent_id is not None else t("reminder.task.title")
    return title, prefix + item.title


async def notify(title: str, body: str) -> bool:
    from guppi import device

    if device.on_android():
        # The phone's notification brings its own sound; the desktop's chime and voice have no speaker there (E169).
        return device.notify(title, body)
    # Announced either way: the banner is easy to miss, and a spoken or chimed
    # reminder is the point of switching it on. Runs on its own thread.
    announce_service.announce(title, body)
    try:
        from desktop_notifier import DesktopNotifier
    except ImportError:
        log.info("desktop-notifier not installed; reminder: %s — %s", title, body)
        return False
    try:
        await DesktopNotifier(app_name="GUPPI").send(title=title, message=body)
        return True
    except Exception:  # noqa: BLE001 — notifications must never crash the app
        log.exception("sending notification failed")
        return False


# How many titles the in-app notice names before it trails off.
NOTICE_TITLES = 3


def fired_notice(fired: int | list[str]) -> str:
    """The short in-app notice after reminders went out, in the UI language.

    Given the titles, it says what it reminded of: the desktop banner is easy to
    miss, and "1 Erinnerung" alone left the user asking "of what?" (lived in,
    E64). A bare count still gives the old short form.
    """
    if isinstance(fired, int):
        return t("reminder.fired.one") if fired == 1 else t("reminder.fired.other", n=fired)
    if len(fired) == 1:
        return t("reminder.fired.named.one", title=fired[0])
    names = ", ".join(fired[:NOTICE_TITLES]) + (" …" if len(fired) > NOTICE_TITLES else "")
    return t("reminder.fired.named.other", n=len(fired), titles=names)


async def fire_due(now: datetime | None = None) -> list[str]:
    """Send all due reminders and mark them. Returns the titles of what fired."""
    now = now or datetime.now()
    due = due_with_leads(now)
    for item, lead in due:
        title, body = message_for(item, lead)
        await notify(title, body)
    if due:
        mark_reminded([item.id for item, _lead in due], now)
    # The start comes after the due reminders: when both fall into the same
    # tick, the end is the one worth a banner, and the start is then already
    # covered by `reminded_at`.
    starting = due_for_start(now)
    for item in starting:
        title, body = message_for(item, at_start=True)
        await notify(title, body)
    if starting:
        mark_reminded([item.id for item in starting], now)
    return [item.title for item, _lead in due] + [item.title for item in starting]
