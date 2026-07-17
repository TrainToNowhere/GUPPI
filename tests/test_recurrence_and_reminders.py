from datetime import datetime, timedelta

from workplanner.db.models import ItemType, Priority
from workplanner.services import items as items_service
from workplanner.services import recurrence, reminders


def test_next_occurrence_weekly():
    due = datetime(2026, 7, 14, 15, 30)  # Tue
    now = datetime(2026, 7, 15, 8, 0)
    assert recurrence.next_occurrence(due, "weekly:1", now) == datetime(2026, 7, 21, 15, 30)
    assert recurrence.next_occurrence(due, "weekly:2", now) == datetime(2026, 7, 28, 15, 30)
    # several periods elapsed → still the next FUTURE occurrence
    late = datetime(2026, 8, 30, 8, 0)
    assert recurrence.next_occurrence(due, "weekly:2", late) == datetime(2026, 9, 8, 15, 30)


def test_next_occurrence_monthly_weekday():
    due = datetime(2026, 7, 14, 9, 0)  # 2nd Tuesday of July 2026
    now = datetime(2026, 7, 15, 8, 0)
    assert recurrence.next_occurrence(due, "monthly_weekday", now) == datetime(2026, 8, 11, 9, 0)


def test_next_occurrence_unknown_rule():
    assert recurrence.next_occurrence(datetime(2026, 7, 14), "yearly", datetime(2026, 7, 15)) is None


def test_roll_completes_and_clones_once():
    past = datetime(2026, 7, 14, 15, 30)
    now = datetime(2026, 7, 15, 8, 0)
    original = items_service.create(
        ItemType.APPOINTMENT, "Team-Retro", recurrence="weekly:2", due_at=past, priority=Priority.LOW
    )
    assert recurrence.roll(now) == 1

    old = items_service.get(original.id)
    assert old.done is True and old.done_at == past and old.recurrence is None

    appointments = items_service.list_active(ItemType.APPOINTMENT, now=now)
    clones = [a for a in appointments if not a.done]
    assert len(clones) == 1
    clone = clones[0]
    assert clone.due_at == datetime(2026, 7, 28, 15, 30)
    assert clone.recurrence == "weekly:2" and clone.priority == Priority.LOW
    assert clone.reminded_at is None

    assert recurrence.roll(now) == 0  # idempotent


def test_reminders_fire_once_with_lead_time():
    now = datetime(2026, 7, 15, 13, 50)
    soon = items_service.create(ItemType.APPOINTMENT, "Meeting", due_at=datetime(2026, 7, 15, 14, 0))
    items_service.create(ItemType.APPOINTMENT, "Später", due_at=datetime(2026, 7, 15, 18, 0))
    due_task = items_service.create(ItemType.TASK, "Bericht", due_at=datetime(2026, 7, 15, 12, 0))
    items_service.create(ItemType.IDEA, "Idee", due_at=datetime(2026, 7, 15, 12, 0))  # never reminded

    due = reminders.due_for_reminder(now)
    assert {item.id for item in due} == {soon.id, due_task.id}  # 15 min lead hits 14:00

    reminders.mark_reminded([item.id for item in due], now)
    assert reminders.due_for_reminder(now) == []


def test_reminder_message_plain_text():
    item = items_service.create(ItemType.APPOINTMENT, "Meeting", due_at=datetime(2026, 7, 15, 14, 0))
    title, body = reminders.message_for(items_service.get(item.id))
    assert "14:00" in body and "Meeting" in body
    assert "#" not in title + body and "*" not in title + body
