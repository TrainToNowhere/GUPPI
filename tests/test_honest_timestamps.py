"""`Item.updated_at` is the last real change, not the last write.

The mail sync stores a hash on every entry it sent (on its first run on every
entry there is), and a fired reminder stores when it fired. Neither is a change
to the entry; both used to move `updated_at` to "now", which made every topic
look active the day the sync was switched on and kept dormant topics awake.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import items as items_service
from guppi.services import reminders

OLD = datetime(2026, 9, 1, 8, 0)


def old_entry() -> Item:
    item = items_service.create(ItemType.TASK, "alt", tags=["website"])
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = OLD
        row.updated_at = OLD
    return item


def updated_at(item: Item) -> datetime:
    with session() as s:
        return s.get(Item, item.id).updated_at


@pytest.mark.parametrize(
    ("field", "value"),
    [("sync_hash", "abc123"), ("reminded_at", datetime(2026, 11, 23, 9, 0))],
)
def test_bookkeeping_leaves_updated_at_alone(field, value):
    item = old_entry()

    with session() as s:
        setattr(s.get(Item, item.id), field, value)

    assert updated_at(item) == OLD


def test_a_real_change_still_moves_updated_at():
    item = old_entry()

    items_service.update(item.id, title="neu")

    assert updated_at(item) > OLD


def test_a_real_change_together_with_bookkeeping_moves_it_too():
    item = old_entry()

    with session() as s:
        row = s.get(Item, item.id)
        row.title = "neu"
        row.sync_hash = "abc"

    assert updated_at(item) > OLD


def test_marking_a_reminder_is_no_change():
    item = old_entry()

    reminders.mark_reminded([item.id])

    assert updated_at(item) == OLD
