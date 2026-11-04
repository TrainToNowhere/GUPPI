"""The statistics dashboard: usage, tokens, cost, OpenRouter credit.

The dashboard answers three questions the old inference page could not: how
many entries did the user create (and in which category), how many tokens did
the app spend, and how much OpenRouter credit is left. Each of those has a
test here — the numbers must be right, and a missing key or an unreachable
provider must show up as a state, never as a crash.
"""

from datetime import datetime, timedelta

import pytest

from mindunload.db.engine import session
from mindunload.db.models import Item, ItemType
from mindunload.llm.client import log_inference
from mindunload.services import items as items_service
from mindunload.services import settings, stats


def aged(item: Item, days: int) -> Item:
    """Backdate an item — created_at/updated_at default to now on insert."""
    stamp = datetime.now() - timedelta(days=days)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return item


# --- usage: entries by type and category ---------------------------------


def test_entries_are_counted_by_type():
    items_service.create(ItemType.TASK, "Aufgabe 1")
    items_service.create(ItemType.TASK, "Aufgabe 2")
    items_service.create(ItemType.IDEA, "Idee")
    items_service.create(ItemType.NOTE, "Notiz")

    counts = stats.item_counts()

    assert counts["by_type"]["TASK"] == 2
    assert counts["by_type"]["IDEA"] == 1
    assert counts["by_type"]["NOTE"] == 1
    assert counts["by_type"]["APPOINTMENT"] == 0


def test_archived_entries_are_not_counted():
    item = items_service.create(ItemType.TASK, "Archiviert")
    items_service.archive(item.id)

    counts = stats.item_counts()

    assert counts["by_type"]["TASK"] == 0
    # An archived entry is not in the time windows either — the whole page
    # shows what is there, not what once was there.
    assert "TASK" not in counts["today"]


def test_entries_are_counted_per_day_week_and_month():
    items_service.create(ItemType.TASK, "Heute")
    aged(items_service.create(ItemType.IDEA, "Letzte Woche"), days=8)
    aged(items_service.create(ItemType.NOTE, "Letzter Monat"), days=40)

    counts = stats.item_counts()

    assert counts["today"].get("TASK") == 1
    # Eight days back is last week, not this one.
    assert "IDEA" not in counts["this_week"]
    assert "NOTE" not in counts["this_month"]


def test_categories_are_ranked_by_count():
    for title in ("A", "B", "C"):
        item = items_service.create(ItemType.TASK, title)
        with session() as s:
            s.get(Item, item.id).category = "Arbeit"
    item = items_service.create(ItemType.IDEA, "D")
    with session() as s:
        s.get(Item, item.id).category = "Privat"

    top = stats.item_counts()["top_categories"]

    assert top[0]["category"] == "Arbeit"
    assert top[0]["count"] == 3
    assert top[0]["type"] == "TASK"
    assert top[1]["category"] == "Privat"


def test_entries_without_a_category_do_not_fill_the_category_list():
    items_service.create(ItemType.TASK, "Ohne Kategorie")

    counts = stats.item_counts()

    assert counts["top_categories"] == []
    assert counts["uncategorised"] == 1


def test_captures_are_counted_by_state():
    from mindunload.db.models import Capture, CaptureStatus

    with session() as s:
        s.add(Capture(raw_text="Eins", status=CaptureStatus.DONE))
        s.add(Capture(raw_text="Zwei", status=CaptureStatus.FAILED))
        s.add(Capture(raw_text="Drei", status=CaptureStatus.PENDING))

    counts = stats.captures_processed()

    assert counts["today"] == 3
    assert counts["today_done"] == 1
    assert counts["today_failed"] == 1


# --- tokens and cost ------------------------------------------------------


def test_tokens_are_summed_per_model():
    log_inference("parse_items", "qwen3:8b", 1000, 100, 40)
    log_inference("parse_items", "qwen3:8b", 1000, 200, 60)
    log_inference("review", "qwen3:14b", 2000, 50, 10)

    totals = stats.token_totals()

    assert totals["total_prompt_tokens"] == 350
    assert totals["total_output_tokens"] == 110
    assert totals["total_tokens"] == 460
    qwen8 = next(m for m in totals["models"] if m["model"] == "qwen3:8b")
    assert qwen8["calls"] == 2
    assert qwen8["total_tokens"] == 400


def test_a_local_model_costs_nothing():
    log_inference("parse_items", "qwen3:8b", 1000, 100, 40)

    totals = stats.token_totals()

    assert totals["total_cost"] == 0
    assert totals["remote_cost"] == 0
    assert totals["models"][0]["provider"] == "local"


def test_a_cloud_call_is_costed_with_the_catalogue_price(monkeypatch):
    """The price comes from the catalogue the settings already keep fresh."""
    monkeypatch.setattr(
        stats,
        "_price_map",
        lambda: {"qwen/qwen3-32b": (0.000001, 0.000002)},
    )
    log_inference("research", "openrouter/qwen/qwen3-32b", 5000, 1_000_000, 500_000)

    totals = stats.token_totals()

    # 1M prompt tokens at 1$/M plus 500k output at 2$/M.
    assert totals["remote_cost"] == pytest.approx(2.0)
    assert totals["total_cost"] == pytest.approx(2.0)
    assert totals["remote_calls"] == 1
    assert totals["models"][0]["provider"] == "openrouter"
    assert totals["models"][0]["priced"] is True
    # The provider prefix is dropped for display but kept in the raw name.
    assert totals["models"][0]["display"] == "qwen/qwen3-32b"


def test_a_cloud_model_without_a_known_price_says_so(monkeypatch):
    """An unknown price must not read like a free call."""
    monkeypatch.setattr(stats, "_price_map", lambda: {})
    log_inference("research", "openrouter/qwen/qwen3-32b", 5000, 1_000_000, 500_000)

    model = stats.token_totals()["models"][0]

    assert model["priced"] is False
    assert model["cost"] == 0


def test_the_daily_history_keeps_empty_days():
    log_inference("parse_items", "qwen3:8b", 1000, 100, 40)

    history = stats.token_history(days=7)

    assert len(history) == 7
    assert sum(row["prompt_tokens"] for row in history) == 100
    # A day without traffic stays a zero row — the chart needs a real axis.
    assert any(row["prompt_tokens"] == 0 for row in history)


def test_the_daily_history_separates_local_from_cloud():
    log_inference("parse_items", "qwen3:8b", 1000, 100, 40)
    log_inference("research", "openrouter/qwen/qwen3-32b", 5000, 10_000, 5_000)

    history = stats.token_history(days=1)

    assert history[0]["prompt_tokens"] == 10_100
    assert history[0]["remote_prompt_tokens"] == 10_000
    assert history[0]["remote_calls"] == 1


# --- the model matrix: spend and health in one row ------------------------


def test_the_matrix_puts_the_spend_and_the_health_in_one_row():
    """A model needs both halves at once: what it costs and how it behaves."""
    log_inference("parse_items", "qwen3:8b", 2000, 100, 40, validation_retries=1)
    log_inference("parse_items", "qwen3:8b", 2000, 100, 40)

    row = next(r for r in stats.model_matrix() if r["model"] == "qwen3:8b")

    assert row["calls"] == 2
    assert row["total_tokens"] == 280
    assert row["prompt_tokens"] == 200
    assert row["output_tokens"] == 80
    assert row["avg_ms"] == 2000
    assert row["retries"] == 1
    assert row["retry_rate"] == 0.5
    assert row["tokens_per_call"] == 140
    assert row["provider"] == "local"


def test_the_matrix_prices_a_cloud_model(monkeypatch):
    monkeypatch.setattr(stats, "_price_map", lambda: {"qwen/qwen3-32b": (0.000001, 0.000002)})
    log_inference("research", "openrouter/qwen/qwen3-32b", 5000, 1_000_000, 500_000)

    row = next(r for r in stats.model_matrix() if r["model"] == "openrouter/qwen/qwen3-32b")

    assert row["provider"] == "openrouter"
    assert row["cost"] == pytest.approx(2.0)
    assert row["priced"] is True


def test_the_budget_separates_the_month_from_the_window():
    """The month is not the window: an entry from the month before still
    counts in the 30 days, but not in the current month.

    The "now" is pinned to the first of a month so the test does not depend
    on the day it runs: three days before that is always the month before.
    """
    from mindunload.db.models import InferenceLog

    now = datetime.now().replace(day=1, hour=12, minute=0, second=0, microsecond=0)
    with session() as s:
        s.add(
            InferenceLog(
                feature="parse_items", model="qwen3:8b", duration_ms=1000,
                prompt_tokens=50, output_tokens=20, created_at=now - timedelta(days=3),
            )
        )
        s.add(
            InferenceLog(
                feature="parse_items", model="qwen3:8b", duration_ms=1000,
                prompt_tokens=100, output_tokens=40, created_at=now - timedelta(hours=1),
            )
        )

    numbers = stats.budget(now=now)

    # Both are inside the 30-day window, only one is in the month.
    assert numbers["total_calls"] == 2
    assert numbers["total_tokens"] == 210
    assert numbers["month_calls"] == 1
    assert numbers["month_tokens"] == 140


def test_an_entry_outside_the_window_is_not_counted():
    from mindunload.db.models import InferenceLog

    now = datetime.now()
    with session() as s:
        s.add(
            InferenceLog(
                feature="parse_items", model="qwen3:8b", duration_ms=1000,
                prompt_tokens=50, output_tokens=20, created_at=now - timedelta(days=60),
            )
        )

    numbers = stats.budget(now=now)

    assert numbers["total_calls"] == 0
    assert numbers["month_calls"] == 0


# --- OpenRouter credit ----------------------------------------------------

def test_without_a_key_the_credit_snapshot_says_so(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "")

    def no_call(*args, **kwargs):
        raise AssertionError("the provider must not be asked without a key")

    monkeypatch.setattr(stats.requests, "get", no_call)

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "no_key"
    assert snapshot.remaining is None


def test_the_credit_is_shown_even_while_the_cloud_is_off(monkeypatch):
    """The switch says whether inputs may leave the machine; the credit is a
    property of the account and stays visible either way."""
    settings.set("openrouter_enabled", "0")
    settings.set("openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(
        stats.requests,
        "get",
        lambda *a, **k: _Response(200, {"data": {"total_credits": 20.0, "total_usage": 5.0}}),
    )

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "ok"
    assert snapshot.remaining == pytest.approx(15.0)


class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_the_remaining_credit_is_total_minus_usage(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(
        stats.requests,
        "get",
        lambda *a, **k: _Response(200, {"data": {"total_credits": 50.0, "total_usage": 12.5}}),
    )

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "ok"
    assert snapshot.remaining == pytest.approx(37.5)
    assert snapshot.total == pytest.approx(50.0)
    assert snapshot.used == pytest.approx(12.5)


def test_an_unreachable_provider_is_a_state_not_a_crash(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "sk-or-test")

    def boom(*args, **kwargs):
        raise stats.requests.RequestException("no network")

    monkeypatch.setattr(stats.requests, "get", boom)

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "error"
    assert snapshot.remaining is None
    assert snapshot.error


def test_the_snapshot_is_cached_but_a_forced_read_asks_again(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "sk-or-test")
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return _Response(200, {"data": {"total_credits": 10.0, "total_usage": 0.0}})

    monkeypatch.setattr(stats.requests, "get", counted)

    stats.credits_snapshot(force=True)
    stats.credits_snapshot()  # served from the cache
    stats.credits_snapshot(force=True)

    assert len(calls) == 2
