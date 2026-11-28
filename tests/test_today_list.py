"""The Heute dashboard lists an entry once, and only today's.

A daily recurring appointment used to stand on the dashboard twice: the 24 h
hide rule of the item lists let yesterday's occurrence through, and with only
a time on the row, "15:00 Backup ausführen" appeared twice.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from guppi.db.models import ItemType
from guppi.services import items as items_service

NOW = datetime(2026, 7, 31, 9, 0)


def test_yesterdays_occurrence_is_not_on_todays_board():
    items_service.create(
        ItemType.APPOINTMENT, "Backup ausführen", due_at=NOW.replace(hour=15) - timedelta(days=1)
    )
    items_service.create(ItemType.APPOINTMENT, "Backup ausführen", due_at=NOW.replace(hour=15))

    appointments = items_service.list_today(NOW)["appointments"]

    assert [i.due_at for i in appointments] == [NOW.replace(hour=15)]


def test_tomorrows_appointment_is_not_on_todays_board():
    items_service.create(
        ItemType.APPOINTMENT, "Kickoff", due_at=NOW.replace(hour=10) + timedelta(days=1)
    )
    assert items_service.list_today(NOW)["appointments"] == []


def test_an_overdue_task_stays_on_the_board():
    """Unlike an appointment, a task that is late is exactly what the day is for."""
    items_service.create(ItemType.TASK, "Angebot kalkulieren", due_at=NOW - timedelta(days=3))
    tasks = items_service.list_today(NOW)["tasks"]
    assert [i.title for i in tasks] == ["Angebot kalkulieren"]


def test_a_task_put_off_in_the_reminders_stays_on_the_board():
    """"Later" answers the reminder; it does not move the due date. A task due
    today or overdue must stay on the board even while it is snoozed."""
    due = items_service.create(ItemType.TASK, "Guidelines überarbeiten", due_at=NOW.replace(hour=16))
    late = items_service.create(ItemType.TASK, "Angebot kalkulieren", due_at=NOW - timedelta(days=1))
    for item in (due, late):
        items_service.update(item.id, snoozed_until=NOW + timedelta(days=1))

    tasks = items_service.list_today(NOW)["tasks"]

    assert [i.title for i in tasks] == ["Angebot kalkulieren", "Guidelines überarbeiten"]
