from datetime import datetime, timedelta

from conftest import FakeLlmClient

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemType
from workplanner.llm.schemas import CleanupSuggestion, CleanupSuggestions
from workplanner.services import cleanup, inference, resurface
from workplanner.services import items as items_service
from workplanner.services import settings


def aged(item: Item, days: int) -> Item:
    """Backdate an item — created_at/updated_at default to now on insert."""
    stamp = datetime.now() - timedelta(days=days)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return items_service.get(item.id)


# --- cleanup --------------------------------------------------------------


def test_cleanup_only_offers_stale_candidates():
    fresh = items_service.create(ItemType.TASK, "Heute angelegt")
    old = aged(items_service.create(ItemType.TASK, "Alt"), days=30)
    assert [i.id for i in cleanup.candidates()] == [old.id]
    assert fresh.id not in [i.id for i in cleanup.candidates()]


def test_cleanup_drops_hallucinated_ids():
    old = aged(items_service.create(ItemType.TASK, "Alt"), days=30)
    client = FakeLlmClient(
        {
            "cleanup": [
                CleanupSuggestions(
                    suggestions=[
                        CleanupSuggestion(item_id=old.id, kind="OBSOLETE", reason="Termin vorbei."),
                        CleanupSuggestion(item_id=9999, kind="DUPLICATE", reason="Erfunden."),
                    ]
                )
            ]
        }
    )
    suggestions = cleanup.suggest(client)
    assert [s["item_id"] for s in suggestions] == [old.id]
    assert suggestions[0]["title"] == "Alt"


def test_cleanup_without_candidates_skips_inference():
    items_service.create(ItemType.TASK, "Frisch")
    client = FakeLlmClient({})
    assert cleanup.suggest(client) == []
    assert client.calls == []


def test_cleanup_suggestion_archives_only_on_accept():
    old = aged(items_service.create(ItemType.TASK, "Alt"), days=30)
    client = FakeLlmClient(
        {
            "cleanup": [
                CleanupSuggestions(
                    suggestions=[CleanupSuggestion(item_id=old.id, kind="DONE", reason="Fertig.")]
                )
            ]
        }
    )
    cleanup.suggest(client)
    assert items_service.get(old.id).archived_at is None  # suggesting must not change data
    cleanup.accept(old.id)
    assert items_service.get(old.id).archived_at is not None


def test_cleanup_is_due_weekly():
    assert cleanup.is_due() is True  # never run before
    cleanup.mark_run()
    assert cleanup.is_due() is False
    settings.set("cleanup_last_date", (datetime.now() - timedelta(days=8)).date().isoformat())
    assert cleanup.is_due() is True


def test_cleanup_is_due_with_corrupt_setting():
    settings.set("cleanup_last_date", "not-a-date")
    assert cleanup.is_due() is True


# --- resurfacing ----------------------------------------------------------


def test_resurface_only_old_undated_open_items():
    old = aged(items_service.create(ItemType.IDEA, "Alte Idee"), days=30)
    aged(items_service.create(ItemType.TASK, "Alt mit Datum", due_at=datetime.now()), days=30)
    aged(items_service.create(ItemType.APPOINTMENT, "Alter Termin"), days=30)
    items_service.create(ItemType.TASK, "Neue Aufgabe")
    done = aged(items_service.create(ItemType.TASK, "Alt erledigt"), days=30)
    items_service.set_done(done.id, True)

    assert [i.id for i in resurface.due()] == [old.id]


def test_resurface_later_snoozes_out_of_the_list():
    old = aged(items_service.create(ItemType.TASK, "Alt"), days=30)
    resurface.later(old.id)
    assert resurface.due() == []
    assert items_service.get(old.id).snoozed_until > datetime.now()


def test_resurface_done_and_discard():
    first = aged(items_service.create(ItemType.TASK, "A"), days=30)
    second = aged(items_service.create(ItemType.TASK, "B"), days=30)
    resurface.mark_done(first.id)
    resurface.discard(second.id)
    assert items_service.get(first.id).done is True
    assert items_service.get(second.id).archived_at is not None
    assert resurface.due() == []


# --- inference log --------------------------------------------------------


def test_inference_summary_groups_and_computes_throughput():
    from workplanner.llm.client import log_inference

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
    from workplanner.llm.client import log_inference

    log_inference("parse_items", "qwen3:8b", 1000, 10, 10)
    assert inference.summary(days=30) != []
    assert inference.summary(now=datetime.now() + timedelta(days=31), days=30) == []
