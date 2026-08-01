"""Desktop reminders for appointments and due tasks (Phase 1 core feature).

Pure DB logic here (query + mark), so it is unit-testable; the notification
itself is a thin wrapper that degrades gracefully when desktop-notifier is
not installed. Notification text is plain text, never Markdown (lesson #7).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import or_, select

from mindunload.db.engine import session
from mindunload.db.models import Item, ItemType
from mindunload.i18n import t
from mindunload.services import announce as announce_service
from mindunload.services import settings

log = logging.getLogger(__name__)


def due_for_reminder(now: datetime | None = None) -> list[Item]:
    """Items whose reminder should fire now (not yet reminded)."""
    now = now or datetime.now()
    lead = timedelta(minutes=int(settings.get("reminder_lead_minutes") or "15"))
    with session() as s:
        rows = list(
            s.scalars(
                select(Item).where(
                    Item.archived_at.is_(None),
                    Item.done.is_(False),
                    Item.reminded_at.is_(None),
                    Item.due_at.is_not(None),
                    Item.type.in_([ItemType.APPOINTMENT, ItemType.TASK]),
                    or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
                )
            ).all()
        )
    result = []
    for item in rows:
        threshold = item.due_at - lead if item.type == ItemType.APPOINTMENT else item.due_at
        if threshold <= now:
            result.append(item)
    return result


def mark_reminded(item_ids: list[int], now: datetime | None = None) -> None:
    now = now or datetime.now()
    with session() as s:
        for item in s.scalars(select(Item).where(Item.id.in_(item_ids))).all():
            item.reminded_at = now


def message_for(item: Item) -> tuple[str, str]:
    """(title, body) for the notification — plain text only."""
    if item.type == ItemType.APPOINTMENT:
        return t("reminder.appointment.title"), t(
            "reminder.appointment.body", time=item.due_at.strftime("%H:%M"), title=item.title
        )
    return t("reminder.task.title"), item.title


async def notify(title: str, body: str) -> bool:
    # Announced either way: the banner is easy to miss, and a spoken or chimed
    # reminder is the point of switching it on. Runs on its own thread.
    announce_service.announce(title, body)
    try:
        from desktop_notifier import DesktopNotifier
    except ImportError:
        log.info("desktop-notifier not installed; reminder: %s — %s", title, body)
        return False
    try:
        await DesktopNotifier(app_name="MindUnload Desktop").send(title=title, message=body)
        return True
    except Exception:  # noqa: BLE001 — notifications must never crash the app
        log.exception("sending notification failed")
        return False


async def fire_due(now: datetime | None = None) -> int:
    """Send all due reminders and mark them. Returns how many fired."""
    due = due_for_reminder(now)
    for item in due:
        title, body = message_for(item)
        await notify(title, body)
    if due:
        mark_reminded([item.id for item in due], now)
    return len(due)
