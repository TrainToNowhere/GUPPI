"""GET /api/stats?period=: the period-based payload for the statistics page."""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from guppi.db.engine import session
from guppi.db.models import Item, ItemEvent, ItemType
from guppi.llm.client import log_inference
from guppi.services import items as items_service
from guppi.web.app import create_app


def aged(item: Item, days: int) -> Item:
    stamp = datetime.now() - timedelta(days=days)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return item


def stats(period: str) -> dict:
    response = TestClient(create_app()).get("/api/stats", params={"period": period})
    assert response.status_code == 200
    return response.json()


def test_period_counts_created_and_closed():
    aged(items_service.create(ItemType.TASK, "alt"), 40)
    b = items_service.create(ItemType.TASK, "neu")
    items_service.set_done(b.id, True)

    body = stats("30d")

    assert body["entries"]["kpis"]["created"] == 1
    assert body["entries"]["kpis"]["closed"] == 1
    assert len(body["entries"]["heatmap"]) == 30


def test_created_prev_counts_the_period_before():
    aged(items_service.create(ItemType.TASK, "vorher"), 40)
    items_service.create(ItemType.TASK, "jetzt")

    kpis = stats("30d")["entries"]["kpis"]

    assert kpis["created"] == 1
    assert kpis["created_prev"] == 1


def test_period_defaults_to_30_days():
    body = TestClient(create_app()).get("/api/stats").json()

    assert body["period"] == "30d"


@pytest.mark.parametrize("bad", ["5y", "", "7D", "30d; drop"])
def test_unknown_period_is_rejected(bad):
    assert TestClient(create_app()).get("/api/stats", params={"period": bad}).status_code == 400


def test_lead_days_is_the_mean_time_to_close():
    item = items_service.create(ItemType.TASK, "x")
    aged(item, 4)
    items_service.set_done(item.id, True)
    other = items_service.create(ItemType.TASK, "y")
    aged(other, 2)
    items_service.set_done(other.id, True)

    assert stats("30d")["entries"]["kpis"]["lead_days"] == pytest.approx(3.0, abs=0.01)


def test_lead_days_is_null_without_closed_items():
    items_service.create(ItemType.TASK, "offen")

    assert stats("30d")["entries"]["kpis"]["lead_days"] is None


def test_open_and_overdue_are_counted_now():
    items_service.create(ItemType.TASK, "faellig", due_at=datetime.now() - timedelta(days=2))
    items_service.create(ItemType.TASK, "spaeter", due_at=datetime.now() + timedelta(days=2))
    done = items_service.create(ItemType.TASK, "erledigt", due_at=datetime.now() - timedelta(days=2))
    items_service.set_done(done.id, True)

    kpis = stats("30d")["entries"]["kpis"]

    assert kpis["open"] == 2
    assert kpis["overdue"] == 1


def test_open_ideas_count_as_open_and_overdue_but_notes_and_appointments_never():
    """User rule 2026-11-19: tasks, goals, shopping items and ideas can be
    ticked off; while not ticked they are open, and past their due date they
    are overdue. Notes and appointments are never open."""
    items_service.create(ItemType.IDEA, "idee offen", due_at=datetime.now() - timedelta(days=1))
    items_service.create(ItemType.NOTE, "notiz", due_at=datetime.now() - timedelta(days=1))
    items_service.create(ItemType.APPOINTMENT, "termin", due_at=datetime.now() - timedelta(days=1))

    kpis = stats("30d")["entries"]["kpis"]

    assert kpis["open"] == 1
    assert kpis["overdue"] == 1


def test_recurring_exceptions_are_left_out():
    item = items_service.create(ItemType.TASK, "serie", due_at=datetime.now())
    with session() as s:
        row = s.get(Item, item.id)
        row.recurrence_exceptions = [row.due_at.isoformat(timespec="minutes")]
    from guppi.services import recurrence

    with session() as s:
        assert recurrence.is_exception(s.get(Item, item.id))

    assert stats("30d")["entries"]["kpis"]["created"] == 0


@pytest.mark.parametrize("period, count", [("7d", 7), ("30d", 5), ("90d", 13)])
def test_bucket_count_per_period(period, count):
    assert len(stats(period)["entries"]["buckets"]) == count
    assert len(stats(period)["ai"]["buckets"]) == count


def test_year_has_one_bucket_per_iso_week_since_january():
    today = date.today()
    first = date(today.year, 1, 1)
    expected = (today - timedelta(days=today.weekday()) - (first - timedelta(days=first.weekday()))).days // 7 + 1

    body = stats("year")

    assert len(body["entries"]["buckets"]) == expected
    assert len(body["entries"]["heatmap"]) == (today - first).days + 1
    assert body["entries"]["buckets"][0]["start"].startswith(first.isoformat())


def test_bucket_overdue_is_reconstructed_from_due_and_done_dates():
    # Due 3 days ago, closed yesterday: overdue at the end of the days in between only.
    item = items_service.create(ItemType.TASK, "x", due_at=datetime.now() - timedelta(days=3))
    aged(item, 6)
    items_service.set_done(item.id, True)
    with session() as s:
        s.get(Item, item.id).done_at = datetime.now() - timedelta(days=1)

    buckets = stats("7d")["entries"]["buckets"]

    # Oldest first. A day counts when its end is past the due date and the item
    # was still open then: the days ending 2 and 1 days ago.
    assert [b["overdue"] for b in buckets] == [0, 0, 0, 1, 1, 0, 0]


def test_bucket_overdue_ignores_items_archived_before_the_bucket_end():
    item = items_service.create(ItemType.TASK, "x", due_at=datetime.now() - timedelta(days=5))
    aged(item, 6)
    with session() as s:
        s.get(Item, item.id).archived_at = datetime.now() - timedelta(days=3)

    buckets = stats("7d")["entries"]["buckets"]

    # Overdue from the day its due date has passed until the day it was archived.
    assert [b["overdue"] for b in buckets] == [0, 1, 1, 0, 0, 0, 0]


def test_types_heatmap_and_log():
    items_service.create(ItemType.TASK, "a")
    done = items_service.create(ItemType.TASK, "b")
    items_service.set_done(done.id, True)
    items_service.create(ItemType.IDEA, "c")
    with session() as s:
        s.add(ItemEvent(kind="changed", title="umbenannt", item_id=done.id))

    entries = stats("7d")["entries"]

    types = {row["type"]: row for row in entries["types"]}
    assert types["TASK"]["total"] == 2 and types["TASK"]["open"] == 1
    assert types["IDEA"]["total"] == 1
    assert sum(day["count"] for day in entries["heatmap"]) >= 1
    assert entries["log"][0]["title"] == "umbenannt"
    assert entries["log"][0]["type"] == "TASK"


# --- the AI tab ------------------------------------------------------------


def test_ai_tab_counts_calls_per_model():
    log_inference(feature="capture", model="gemma", duration_ms=200, prompt_tokens=10, output_tokens=5)

    body = stats("7d")

    (row,) = body["ai"]["models"]
    assert row["model"] == "gemma" and row["calls"] == 1 and row["cost"] is None
    assert row["share"] == 1.0
    assert body["ai"]["kpis"]["calls"] == 1
    assert body["ai"]["kpis"]["prompt_tokens"] == 10
    assert body["ai"]["kpis"]["avg_ms"] == 200
    assert body["ai"]["recent"][0]["tokens"] == 15
    assert sum(b["by_model"].get("gemma", 0) for b in body["ai"]["buckets"]) == 1


def test_ai_cost_is_the_sum_of_known_costs():
    log_inference(feature="research", model="openrouter/x", duration_ms=900, prompt_tokens=100, output_tokens=50, cost_usd=0.01)
    log_inference(feature="research", model="openrouter/x", duration_ms=900, prompt_tokens=100, output_tokens=50, cost_usd=0.02)
    log_inference(feature="capture", model="gemma", duration_ms=200, prompt_tokens=10, output_tokens=5)

    ai = stats("7d")["ai"]

    assert ai["kpis"]["cost"] == pytest.approx(0.03)
    assert {f["feature"]: f["cost"] for f in ai["features"]} == {"research": pytest.approx(0.03), "capture": None}


def test_ai_buckets_carry_the_cost_per_model():
    log_inference(feature="research", model="openrouter/x", duration_ms=1, prompt_tokens=1, output_tokens=1, cost_usd=0.01)
    log_inference(feature="chat", model="openrouter/x", duration_ms=1, prompt_tokens=1, output_tokens=1, cost_usd=0.02)
    log_inference(feature="capture", model="gemma", duration_ms=1, prompt_tokens=1, output_tokens=1)

    buckets = stats("7d")["ai"]["buckets"]

    totals = {}
    for bucket in buckets:
        for model, value in bucket["cost_by_model"].items():
            totals[model] = totals.get(model, 0) + value
    assert totals == {"openrouter/x": pytest.approx(0.03)}
    # all three calls happened now, so they share the last bucket: the model
    # without a known cost is absent there, not listed with zero
    filled = [bucket for bucket in buckets if bucket["cost_by_model"]]
    assert len(filled) == 1
    assert filled[0] is buckets[-1]
    assert set(filled[0]["cost_by_model"]) == {"openrouter/x"}
    assert filled[0]["cost_by_model"]["openrouter/x"] == pytest.approx(0.03)


def test_ai_costs_list_every_call_with_a_known_cost_oldest_first():
    from guppi.db.models import InferenceLog

    with session() as s:
        s.add(InferenceLog(feature="research", model="openrouter/x", duration_ms=1, prompt_tokens=1,
                           output_tokens=1, cost_usd=0.02, created_at=datetime.now() - timedelta(hours=2)))
    log_inference(feature="chat", model="openrouter/y", duration_ms=1, prompt_tokens=1, output_tokens=1, cost_usd=0.01)
    log_inference(feature="capture", model="gemma", duration_ms=1, prompt_tokens=1, output_tokens=1)

    costs = stats("7d")["ai"]["costs"]

    assert [(c["feature"], c["model"], c["cost"]) for c in costs] == [
        ("research", "openrouter/x", pytest.approx(0.02)),
        ("chat", "openrouter/y", pytest.approx(0.01)),
    ]
    assert all("at" in c for c in costs)


def test_ai_costs_are_capped_to_the_latest_calls_and_flag_the_cut():
    from guppi.db.models import InferenceLog
    from guppi.services.stats_period import COSTS_LIMIT

    assert COSTS_LIMIT == 200
    base = datetime.now() - timedelta(hours=5)
    with session() as s:
        for index in range(COSTS_LIMIT + 5):
            s.add(InferenceLog(feature="research", model="openrouter/x", duration_ms=1, prompt_tokens=1,
                               output_tokens=1, cost_usd=0.001 * (index + 1),
                               created_at=base + timedelta(seconds=index)))

    ai = stats("7d")["ai"]

    assert len(ai["costs"]) == COSTS_LIMIT
    assert ai["costs_truncated"] is True
    # the five oldest are gone; what is left stays oldest first
    assert ai["costs"][0]["cost"] == pytest.approx(0.006)
    assert ai["costs"][-1]["cost"] == pytest.approx(0.001 * (COSTS_LIMIT + 5))
    # the totals still count every call
    assert ai["kpis"]["cost"] == pytest.approx(sum(0.001 * (i + 1) for i in range(COSTS_LIMIT + 5)))


def test_ai_costs_are_not_flagged_when_they_fit():
    log_inference(feature="chat", model="openrouter/y", duration_ms=1, prompt_tokens=1, output_tokens=1, cost_usd=0.01)

    ai = stats("7d")["ai"]

    assert len(ai["costs"]) == 1
    assert ai["costs_truncated"] is False


def test_ai_models_are_sorted_by_calls_with_share():
    for _ in range(3):
        log_inference(feature="capture", model="gemma", duration_ms=1, prompt_tokens=1, output_tokens=1)
    log_inference(feature="capture", model="qwen", duration_ms=1, prompt_tokens=1, output_tokens=1)

    models = stats("7d")["ai"]["models"]

    assert [m["model"] for m in models] == ["gemma", "qwen"]
    assert models[0]["share"] == pytest.approx(0.75)


def test_ai_ignores_calls_outside_the_period():
    from guppi.db.models import InferenceLog

    with session() as s:
        s.add(InferenceLog(feature="capture", model="gemma", duration_ms=1, prompt_tokens=1,
                           output_tokens=1, created_at=datetime.now() - timedelta(days=20)))

    assert stats("7d")["ai"]["kpis"]["calls"] == 0
    assert stats("30d")["ai"]["kpis"]["calls"] == 1
    assert stats("7d")["ai"]["kpis"]["cost"] is None


def test_ai_credits_are_null_without_a_key():
    assert stats("7d")["ai"]["credits"] is None


def test_overdue_plan_root_is_neither_open_nor_overdue():
    from guppi.db.models import PlanKind
    from guppi.services import planner

    start = datetime.now() - timedelta(days=10)
    planner.create_plan("KW alt", PlanKind.WEEK, start, start + timedelta(days=6))

    kpis = stats("30d")["entries"]["kpis"]

    assert kpis["overdue"] == 0
    assert kpis["open"] == 0


def test_plan_roots_are_left_out_of_created_closed_and_types():
    """User decision 2026-11-19: a plan is a container, so the entry
    statistics count only its steps — never the plan root itself."""
    from guppi.db.models import PlanKind
    from guppi.services import planner

    start = datetime.now() - timedelta(days=1)
    plan = planner.create_plan("KW", PlanKind.WEEK, start, start + timedelta(days=6))
    items_service.set_done(plan.id, True)

    entries = stats("30d")["entries"]

    assert entries["kpis"]["created"] == 0
    assert entries["kpis"]["closed"] == 0
    assert entries["types"] == []


# --- what became of what was meant (cohorts) ------------------------------


def test_fate_follows_each_entry_from_the_bucket_it_was_captured_in():
    kept = aged(items_service.create(ItemType.TASK, "erledigt"), 3)
    items_service.set_done(kept.id, True)
    aged(items_service.create(ItemType.IDEA, "offen"), 3)
    dropped = aged(items_service.create(ItemType.GOAL, "losgelassen"), 3)
    items_service.archive(dropped.id)
    aged(items_service.create(ItemType.NOTE, "notiz zählt nicht"), 3)
    aged(items_service.create(ItemType.TASK, "zu alt"), 40)

    fate = stats("30d")["entries"]["fate"]

    totals = {key: sum(bucket[key] for bucket in fate["buckets"]) for key in ("done", "open", "let_go")}
    assert totals == {"done": 1, "open": 1, "let_go": 1}
    assert fate["kept"] == pytest.approx(1 / 3, abs=0.01)


def test_a_done_entry_that_was_archived_later_still_counts_as_done():
    item = aged(items_service.create(ItemType.TASK, "x"), 2)
    items_service.set_done(item.id, True)
    items_service.archive(item.id)

    fate = stats("7d")["entries"]["fate"]

    assert sum(bucket["done"] for bucket in fate["buckets"]) == 1
    assert sum(bucket["let_go"] for bucket in fate["buckets"]) == 0


def test_fate_without_intentions_has_no_rate():
    fate = stats("7d")["entries"]["fate"]

    assert fate["kept"] is None
    assert len(fate["buckets"]) == 7


def test_calendar_mirrors_are_not_captured_entries():
    """Measured on a real database: 21 % of "created" were appointments of a
    subscribed calendar, most of them in bulk imports — a sync, not a capture."""
    items_service.create(ItemType.TASK, "selbst erfasst")
    mirror = items_service.create(ItemType.APPOINTMENT, "Jour fixe")
    with session() as s:
        s.get(Item, mirror.id).external_source = "ics"

    entries = stats("7d")["entries"]

    assert entries["kpis"]["created"] == 1
    assert [row["type"] for row in entries["types"]] == ["TASK"]


def test_subscribed_tasks_count_as_closed_but_not_as_captured():
    """The overview's rule (agenda.today_entries): what a subscription delivered
    is not new — but a Jira task ticked off here was closed here."""
    task = items_service.create(ItemType.TASK, "ABC-1 Bug")
    with session() as s:
        s.get(Item, task.id).external_source = "jira"
    items_service.set_done(task.id, True)

    kpis = stats("7d")["entries"]["kpis"]

    assert kpis["created"] == 0
    assert kpis["closed"] == 1


def test_the_heatmap_counts_what_was_captured_and_closed_not_syncs():
    """Measured on a real database: 179 of 184 events were automatic sync runs;
    the heatmap showed when the sync ran, not when the user was active."""
    from guppi.services import activity

    activity.record("sync_ics", "Kalender: 0 neu")
    activity.record("sync_mail", "Mail: nichts")
    items_service.create(ItemType.TASK, "erfasst")
    done = items_service.create(ItemType.TASK, "erledigt")
    items_service.set_done(done.id, True)
    mirror = items_service.create(ItemType.APPOINTMENT, "Spiegel")
    with session() as s:
        s.get(Item, mirror.id).external_source = "ics"

    # Read the day off the entries themselves, so a run across midnight does
    # not move the expected bucket (review 2026-11-23).
    with session() as s:
        day = s.get(Item, done.id).created_at.date().isoformat()
    heat = {cell["date"]: cell["count"] for cell in stats("7d")["entries"]["heatmap"]}

    assert heat[day] == 3  # two captured, one closed


# --- time bound in appointments --------------------------------------------


def test_time_in_appointments_counts_hours_per_bucket_series_included():
    from datetime import datetime as dt

    today = dt.combine(date.today(), dt.min.time())
    items_service.create(
        ItemType.APPOINTMENT, "Workshop", due_at=today + timedelta(hours=9), end_at=today + timedelta(hours=11)
    )
    series = items_service.create(
        ItemType.APPOINTMENT, "Daily", due_at=today - timedelta(days=6, hours=-8),
        end_at=today - timedelta(days=6, hours=-8, minutes=-30), recurrence="daily:1",
    )
    items_service.create(ItemType.APPOINTMENT, "Ganztags", due_at=today)  # no end: no time
    assert series.id

    time = stats("7d")["entries"]["appointment_hours"]

    assert len(time) == 7
    assert time[-1]["hours"] == 2.5  # workshop 2 h + daily 0.5 h
    assert sum(b["hours"] for b in time) == 2 + 7 * 0.5


def test_an_entry_without_a_time_is_due_all_day_and_overdue_from_the_next():
    """E49: the same day rule as the overview (dates.isOverdue) and the entry
    list — "Einkaufen" due today without a time is due, not overdue."""
    midnight = datetime.combine(date.today(), datetime.min.time())
    items_service.create(ItemType.TASK, "heute ohne Zeit", due_at=midnight)
    items_service.create(ItemType.TASK, "gestern ohne Zeit", due_at=midnight - timedelta(days=1))

    assert stats("30d")["entries"]["kpis"]["overdue"] == 1


def test_a_bucket_does_not_count_an_entry_without_a_time_on_its_own_day():
    midnight = datetime.combine(date.today(), datetime.min.time())
    item = items_service.create(ItemType.TASK, "x", due_at=midnight - timedelta(days=3))
    aged(item, 6)

    buckets = stats("7d")["entries"]["buckets"]

    # Due three days ago: overdue at the end of the two days after it and today.
    assert [b["overdue"] for b in buckets] == [0, 0, 0, 0, 1, 1, 1]


# --- tokens per second, per purpose and over time (user wish 2026-11-25) ------


def test_tokens_per_second_are_output_tokens_over_the_whole_time():
    """Two calls of one model: 160 tokens in 10 s and 40 in 10 s are 200 in 20 s — 10 t/s, the ratio of the
    sums, not the mean of the ratios (a short call must not weigh like a long one)."""
    log_inference(feature="meeting_notes", model="colibri/qwen36", duration_ms=10_000, prompt_tokens=900, output_tokens=160)
    log_inference(feature="meeting_notes", model="colibri/qwen36", duration_ms=10_000, prompt_tokens=100, output_tokens=40)

    ai = stats("7d")["ai"]

    assert ai["models"][0]["tokens_per_s"] == pytest.approx(10.0)
    assert sorted(row["tokens_per_s"] for row in ai["recent"]) == [pytest.approx(4.0), pytest.approx(16.0)]


def test_a_call_without_output_tokens_or_time_has_no_speed():
    log_inference(feature="chat", model="gemma", duration_ms=0, prompt_tokens=10, output_tokens=5)
    log_inference(feature="chat", model="phi", duration_ms=500, prompt_tokens=10, output_tokens=None)

    ai = stats("7d")["ai"]

    assert {row["model"]: row["tokens_per_s"] for row in ai["models"]} == {"gemma": None, "phi": None}
    assert all(row["tokens_per_s"] is None for row in ai["recent"])


def test_a_purpose_carries_its_tokens_time_and_speed():
    log_inference(feature="parse_items", model="gemma", duration_ms=2_000, prompt_tokens=300, output_tokens=20)
    log_inference(feature="parse_items", model="gemma", duration_ms=4_000, prompt_tokens=500, output_tokens=40)

    (row,) = stats("7d")["ai"]["features"]

    assert (row["prompt_tokens"], row["output_tokens"]) == (800, 60)
    assert row["avg_ms"] == 3_000
    assert row["tokens_per_s"] == pytest.approx(10.0)


def test_a_recent_call_carries_its_tokens_in_and_out_and_its_time():
    log_inference(feature="chat", model="gemma", duration_ms=1_500, prompt_tokens=120, output_tokens=30)

    (row,) = stats("7d")["ai"]["recent"]

    assert (row["prompt_tokens"], row["output_tokens"], row["duration_ms"]) == (120, 30, 1_500)
    assert row["tokens"] == 150


def test_every_bucket_carries_the_figures_the_tiles_draw():
    log_inference(feature="chat", model="gemma", duration_ms=1_000, prompt_tokens=10, output_tokens=5)
    log_inference(feature="research", model="openrouter/x", duration_ms=3_000, prompt_tokens=20, output_tokens=5, cost_usd=0.02)

    buckets = stats("7d")["ai"]["buckets"]

    last = buckets[-1]
    assert (last["calls"], last["tokens"], last["avg_ms"]) == (2, 40, 2_000)
    assert last["cost"] == pytest.approx(0.02)
    empty = buckets[0]
    assert (empty["calls"], empty["tokens"], empty["avg_ms"], empty["cost"]) == (0, 0, None, None)


def test_every_entry_bucket_carries_its_mean_lead_time():
    item = items_service.create(ItemType.TASK, "x")
    stamp = datetime.now() - timedelta(days=3)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    items_service.set_done(item.id, True)

    buckets = stats("7d")["entries"]["buckets"]

    assert buckets[-1]["lead_days"] == pytest.approx(3.0, abs=0.1)
    assert buckets[0]["lead_days"] is None
