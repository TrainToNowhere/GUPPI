"""An appointment may now run for a while: start plus end."""

from __future__ import annotations

from datetime import datetime, timedelta

from workplanner.db.models import ItemType
from workplanner.services import items as items_service
from workplanner.services import recurrence
from workplanner.ui.views.appointments import DEFAULT_MINUTES, _minutes_of, _window_for


def _appointment(start: datetime, end: datetime | None):
    return items_service.create(
        type=ItemType.APPOINTMENT, title="Werkstatt", due_at=start, end_at=end
    )


def test_end_is_stored_and_read_back():
    start = datetime(2026, 7, 29, 9, 0)
    item = _appointment(start, start + timedelta(minutes=90))
    assert items_service.get(item.id).end_at == start + timedelta(minutes=90)


def test_block_length_follows_the_end():
    start = datetime(2026, 7, 29, 9, 0)
    assert _minutes_of(_appointment(start, start + timedelta(minutes=90))) == 90


def test_block_falls_back_when_the_end_is_open():
    item = _appointment(datetime(2026, 7, 29, 9, 0), None)
    assert _minutes_of(item) == DEFAULT_MINUTES


def test_an_end_before_its_start_falls_back_rather_than_going_negative():
    start = datetime(2026, 7, 29, 9, 0)
    item = _appointment(start, start - timedelta(hours=2))
    assert _minutes_of(item) == DEFAULT_MINUTES


def test_the_grid_widens_for_an_appointment_that_ends_late():
    start = datetime(2026, 7, 29, 21, 0)
    item = _appointment(start, start + timedelta(hours=2))
    start_hour, end_hour = _window_for([item])
    assert start_hour <= 21 and end_hour >= 23, (start_hour, end_hour)


def test_the_grid_widens_for_an_early_start():
    item = _appointment(datetime(2026, 7, 29, 6, 30), None)
    start_hour, _ = _window_for([item])
    assert start_hour == 6


def test_a_recurring_appointment_keeps_its_length():
    start = datetime.now() - timedelta(days=1)
    item = items_service.create(
        type=ItemType.APPOINTMENT,
        title="Jour fixe",
        due_at=start,
        end_at=start + timedelta(minutes=45),
        recurrence="weekly:1",
    )
    recurrence.roll()
    following = [
        i
        for i in items_service.list_active(ItemType.APPOINTMENT)
        if i.title == "Jour fixe" and i.id != item.id
    ]
    assert following, "the occurrence did not roll"
    rolled = following[0]
    assert rolled.end_at is not None
    assert rolled.end_at - rolled.due_at == timedelta(minutes=45)
