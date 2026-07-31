"""An appointment may now run for a while: start plus end."""

from __future__ import annotations

from datetime import datetime, timedelta

from workplanner.db.models import ItemType
from workplanner.services import items as items_service
from workplanner.services import recurrence
from workplanner.ui.views.appointments import (
    DEFAULT_MINUTES,
    _clusters,
    _lanes,
    _minutes_of,
    _window_for,
)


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


# --- overlapping appointments share the width -----------------------------


def placed(name: str, top: float, height: float) -> tuple:
    """A drawn block; the layout only reads its geometry."""
    return (name, top, height)


def test_appointments_at_the_same_hour_end_up_in_separate_lanes():
    cluster = _clusters([placed("A", 0, 54), placed("B", 10, 54)])
    assert len(cluster) == 1, "two blocks at the same hour are one cluster"
    lanes = _lanes(cluster[0])
    assert [[e[0] for e in lane] for lane in lanes] == [["A"], ["B"]]


def test_appointments_that_do_not_touch_stay_full_width():
    clusters = _clusters([placed("A", 0, 54), placed("B", 58, 54)])
    assert [[e[0] for e in c] for c in clusters] == [["A"], ["B"]]


def test_a_chain_of_overlaps_is_one_cluster():
    """A and C never meet, but B holds them in the same cluster — otherwise C
    would be drawn over B."""
    clusters = _clusters([placed("A", 0, 60), placed("B", 30, 60), placed("C", 70, 60)])
    assert [[e[0] for e in c] for c in clusters] == [["A", "B", "C"]]


def test_a_lane_is_reused_once_its_block_has_ended():
    """Three blocks, but only two lanes: C fits under A."""
    lanes = _lanes([placed("A", 0, 50), placed("B", 20, 100), placed("C", 60, 50)])
    assert [[e[0] for e in lane] for lane in lanes] == [["A", "C"], ["B"]]


def test_the_widest_block_of_a_cluster_leads():
    """Sorted by start, then by length: the long entry takes the first lane, so
    the short ones stack beside it instead of splitting it."""
    cluster = _clusters([placed("kurz", 0, 26), placed("lang", 0, 120)])[0]
    assert [e[0] for e in cluster] == ["lang", "kurz"]
