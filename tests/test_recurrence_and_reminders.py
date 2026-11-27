from datetime import datetime, timedelta

from guppi.db.models import ItemType, Priority
from guppi.services import items as items_service
from guppi.services import recurrence, reminders


def test_next_occurrence_weekly():
    due = datetime(2026, 7, 14, 15, 30)  # Tue
    now = datetime(2026, 7, 15, 8, 0)
    assert recurrence.next_occurrence(due, "weekly:1", now) == datetime(2026, 7, 21, 15, 30)
    assert recurrence.next_occurrence(due, "weekly:2", now) == datetime(2026, 7, 28, 15, 30)
    # several periods elapsed → still the next FUTURE occurrence
    late = datetime(2026, 8, 30, 8, 0)
    assert recurrence.next_occurrence(due, "weekly:2", late) == datetime(2026, 9, 8, 15, 30)


def test_next_occurrence_daily():
    due = datetime(2026, 7, 14, 15, 30)
    now = datetime(2026, 7, 14, 20, 0)
    assert recurrence.next_occurrence(due, "daily:1", now) == datetime(2026, 7, 15, 15, 30)
    assert recurrence.next_occurrence(due, "daily:2", now) == datetime(2026, 7, 16, 15, 30)
    # several periods elapsed → still the next FUTURE occurrence, aligned to due
    late = datetime(2026, 7, 20, 8, 0)
    assert recurrence.next_occurrence(due, "daily:2", late) == datetime(2026, 7, 20, 15, 30)


def test_next_occurrence_monthly_date():
    due = datetime(2026, 7, 15, 9, 0)
    now = datetime(2026, 7, 16, 8, 0)
    assert recurrence.next_occurrence(due, "monthly_date", now) == datetime(2026, 8, 15, 9, 0)


def test_next_occurrence_monthly_date_clamps_to_month_length():
    # The 31st has no counterpart in short months: clamp, then recover.
    due = datetime(2026, 1, 31, 9, 0)
    assert recurrence.next_occurrence(due, "monthly_date", datetime(2026, 2, 1)) == datetime(2026, 2, 28, 9, 0)
    # From the clamped February date the series must return to the 31st in March.
    assert recurrence.next_occurrence(due, "monthly_date", datetime(2026, 3, 1)) == datetime(2026, 3, 31, 9, 0)


def test_next_occurrence_monthly_weekday():
    due = datetime(2026, 7, 14, 9, 0)  # 2nd Tuesday of July 2026
    now = datetime(2026, 7, 15, 8, 0)
    assert recurrence.next_occurrence(due, "monthly_weekday", now) == datetime(2026, 8, 11, 9, 0)


def test_next_occurrence_unknown_rule():
    # "yearly" was the example once — the phone writes it, so it is known now (E111).
    assert recurrence.next_occurrence(datetime(2026, 7, 14), "fortnightly", datetime(2026, 7, 15)) is None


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


def test_skipped_occurrence_disappears_from_today_and_reminders():
    due = datetime(2026, 7, 15, 14, 0)
    now = datetime(2026, 7, 15, 13, 50)
    series = items_service.create(
        ItemType.APPOINTMENT, "Serie", due_at=due, recurrence="weekly:1"
    )
    recurrence.skip_occurrence(series.id, due)

    assert reminders.due_for_reminder(now) == []
    assert items_service.list_today(now)["appointments"] == []

    recurrence.restore_occurrence(series.id, due)
    assert [item.id for item in reminders.due_for_reminder(now)] == [series.id]
    assert [item.id for item in items_service.list_today(now)["appointments"]] == [series.id]


def test_reminder_message_plain_text():
    item = items_service.create(ItemType.APPOINTMENT, "Meeting", due_at=datetime(2026, 7, 15, 14, 0))
    title, body = reminders.message_for(items_service.get(item.id))
    assert "14:00" in body and "Meeting" in body
    assert "#" not in title + body and "*" not in title + body


# --- what is over does not remind (2026-11-27, E112) --------------------------
# 58 appointments synced from the phone on 2026-11-01, 8 to 12 months in the past, fired
# 58 reminders at the next tick; 11 calendar mirrors did the same on 2026-10-29.

NOW = datetime(2026, 11, 27, 9, 0)


def test_an_appointment_that_is_over_does_not_remind():
    items_service.create(ItemType.APPOINTMENT, "Alt", due_at=datetime(2026, 2, 3, 10, 0))
    items_service.create(ItemType.APPOINTMENT, "Gestern", due_at=datetime(2026, 11, 26, 14, 0),
                         end_at=datetime(2026, 11, 26, 15, 0))

    assert reminders.due_for_reminder(NOW) == []


def test_an_appointment_still_running_reminds_once():
    running = items_service.create(ItemType.APPOINTMENT, "Workshop", due_at=datetime(2026, 11, 27, 8, 0),
                                   end_at=datetime(2026, 11, 27, 12, 0))

    assert [item.id for item in reminders.due_for_reminder(NOW)] == [running.id]


def test_a_task_reminds_up_to_a_day_late_and_not_after():
    morning = items_service.create(ItemType.TASK, "Heute", due_at=datetime(2026, 11, 27, 0, 0))
    items_service.create(ItemType.TASK, "Letzte Woche", due_at=datetime(2026, 11, 20, 12, 0))

    assert [item.id for item in reminders.due_for_reminder(NOW)] == [morning.id]
