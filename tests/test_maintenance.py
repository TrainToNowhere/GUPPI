from datetime import datetime, timedelta

from conftest import FakeLlmClient

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import inference, resurface, selection
from guppi.services import items as items_service
from guppi.services import settings


def aged(item: Item, days: int) -> Item:
    """Backdate an item — created_at/updated_at default to now on insert."""
    stamp = datetime.now() - timedelta(days=days)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return items_service.get(item.id)


# --- resurfacing ----------------------------------------------------------


def test_resurface_only_old_undated_open_items():
    old = aged(items_service.create(ItemType.IDEA, "Alte Idee"), days=30)
    aged(items_service.create(ItemType.TASK, "Alt mit Datum", due_at=datetime.now()), days=30)
    aged(items_service.create(ItemType.APPOINTMENT, "Alter Termin"), days=30)
    items_service.create(ItemType.TASK, "Neue Aufgabe")
    done = aged(items_service.create(ItemType.TASK, "Alt erledigt"), days=30)
    items_service.set_done(done.id, True)

    assert [i.id for i in resurface.due()] == [old.id]


def test_later_on_a_reminder_snoozes_an_old_entry_too():
    old = aged(items_service.create(ItemType.TASK, "Alt"), days=30)
    selection.later(old.id)
    assert resurface.due() == []
    assert items_service.get(old.id).snoozed_until > datetime.now()


def test_done_and_archive_on_a_reminder_settle_an_old_entry():
    first = aged(items_service.create(ItemType.TASK, "A"), days=30)
    second = aged(items_service.create(ItemType.TASK, "B"), days=30)
    selection.done(first.id)
    selection.archive(second.id)
    assert items_service.get(first.id).done is True
    assert items_service.get(second.id).archived_at is not None
    assert resurface.due() == []


# --- inference log --------------------------------------------------------


def test_inference_summary_groups_and_computes_throughput():
    from guppi.llm.client import log_inference

    log_inference("parse_items", "qwen3:8b", 2000, 100, 40, validation_retries=1)
    log_inference("parse_items", "qwen3:8b", 2000, 100, 60)
    log_inference("review", "qwen3:14b", 5000, 200, 50)

    rows = {(r["model"], r["feature"]): r for r in inference.summary()}
    parse = rows[("qwen3:8b", "parse_items")]
    assert parse["calls"] == 2
    assert parse["avg_ms"] == 2000
    assert parse["tokens_per_second"] == 25.0  # 100 tokens over 4 s
    assert parse["retries"] == 1
    assert rows[("qwen3:14b", "review")]["retries"] == 0


def test_inference_summary_ignores_old_entries():
    from guppi.llm.client import log_inference

    log_inference("parse_items", "qwen3:8b", 1000, 10, 10)
    assert inference.summary(days=30) != []
    assert inference.summary(now=datetime.now() + timedelta(days=31), days=30) == []
