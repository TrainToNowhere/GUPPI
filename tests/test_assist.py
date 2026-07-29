from datetime import datetime, timedelta

from workplanner.db.models import ItemType
from workplanner.services import assist, items as items_service

NOW = datetime(2026, 7, 29, 8, 30)


def _section(data: str, heading: str) -> str:
    """The lines under one heading of the briefing data block."""
    block = data.split(f"{heading}:\n", 1)[1]
    return block.split("\n\n", 1)[0]


def test_today_data_lists_open_tasks_goals_and_ideas():
    items_service.create(ItemType.APPOINTMENT, "Standup", due_at=NOW.replace(hour=9))
    items_service.create(ItemType.TASK, "Report abgeben", due_at=NOW.replace(hour=17))
    items_service.create(ItemType.TASK, "Doku aufräumen", due_at=NOW + timedelta(days=4))
    items_service.create(ItemType.GOAL, "Zertifizierung abschließen")
    items_service.create(ItemType.IDEA, "Newsletter starten")

    data = assist._today_data(NOW)

    assert "Standup" in _section(data, "Today's appointments")
    assert "Report abgeben" in _section(data, "Due/overdue tasks")
    assert "Doku aufräumen" in _section(data, "Other open tasks")
    assert "Zertifizierung abschließen" in _section(data, "Open goals")
    assert "Newsletter starten" in _section(data, "Ideas")


def test_today_data_lists_every_entry_only_once():
    old = NOW - timedelta(days=10)
    idea = items_service.create(ItemType.IDEA, "Blog aufsetzen")
    task = items_service.create(ItemType.TASK, "Ablage sortieren")
    items_service.update(idea.id, created_at=old)
    items_service.update(task.id, created_at=old)

    data = assist._today_data(NOW)

    assert "Blog aufsetzen" in _section(data, "Backlog candidates")
    assert "Ablage sortieren" in _section(data, "Backlog candidates")
    assert data.count("Blog aufsetzen") == 1
    assert data.count("Ablage sortieren") == 1


def test_today_data_skips_done_and_snoozed_entries():
    done = items_service.create(ItemType.TASK, "Erledigte Aufgabe")
    snoozed = items_service.create(ItemType.IDEA, "Später-Idee")
    items_service.update(done.id, done=True)
    items_service.update(snoozed.id, snoozed_until=NOW + timedelta(days=3))

    data = assist._today_data(NOW)

    assert "Erledigte Aufgabe" not in data
    assert "Später-Idee" not in data
