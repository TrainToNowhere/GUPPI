"""services/topics.py: the tags seen as topics — what grows, what fell asleep."""

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import items as items_service
from guppi.services import stats_period, topics
from guppi.web.app import create_app

NOW = datetime(2026, 11, 23, 12, 0)


def entry(title: str, tags: list[str], days_ago: int = 0, type: ItemType = ItemType.TASK) -> Item:
    item = items_service.create(type, title, tags=tags)
    stamp = NOW - timedelta(days=days_ago)
    with session() as s:
        row = s.get(Item, item.id)
        row.created_at = stamp
        row.updated_at = stamp
    return item


def close(item: Item, days_ago: int) -> None:
    stamp = NOW - timedelta(days=days_ago)
    with session() as s:
        row = s.get(Item, item.id)
        row.done = True
        row.done_at = stamp
        row.updated_at = stamp


def payload(period: str = "30d") -> dict:
    return topics.topics(stats_period.window(period, NOW), NOW)


def by_name(rows: list[dict]) -> dict[str, dict]:
    return {row["tag"]: row for row in rows}


def test_counts_created_in_window_and_before():
    entry("a", ["kunde"], 2)
    entry("b", ["kunde"], 5)
    entry("c", ["kunde"], 40)

    row = by_name(payload()["active"])["kunde"]

    assert row["created"] == 2
    assert row["created_prev"] == 1
    assert row["trend"] == "rising"


def test_a_topic_without_history_is_new():
    entry("a", ["umzug"], 1)

    assert by_name(payload()["active"])["umzug"]["trend"] == "new"


def test_a_topic_with_less_than_before_is_falling():
    entry("a", ["steuer"], 3)
    entry("b", ["steuer"], 35)
    entry("c", ["steuer"], 36)

    assert by_name(payload()["active"])["steuer"]["trend"] == "falling"


def test_closing_counts_as_activity():
    old = entry("alt", ["garten"], 50)
    close(old, 2)

    row = by_name(payload()["active"])["garten"]

    assert row["created"] == 0
    assert row["closed"] == 1


def test_spellings_fold_onto_one_topic():
    entry("a", ["Kunde"], 1)
    entry("b", ["kunde"], 2)
    entry("c", ["kunde"], 3)

    rows = payload()["active"]

    assert [row["tag"] for row in rows] == ["kunde"]
    assert rows[0]["created"] == 3


def test_the_placeholder_tag_is_no_topic():
    entry("a", ["unsortiert"], 1)
    entry("b", ["unsorted"], 1)

    assert payload()["active"] == []


def test_plans_and_archived_entries_stay_out():
    plan = entry("plan", ["urlaub"], 1, ItemType.GOAL)
    gone = entry("weg", ["urlaub"], 1)
    with session() as s:
        s.get(Item, plan.id).plan_kind = "WEEK"
        s.get(Item, gone.id).archived_at = NOW

    assert payload()["active"] == []


def test_neighbours_are_the_tags_used_together():
    entry("a", ["kunde", "angebot"], 1)
    entry("b", ["kunde", "angebot"], 2)
    entry("c", ["kunde", "rechnung"], 3)

    row = by_name(payload()["active"])["kunde"]

    assert row["neighbours"] == ["angebot", "rechnung"]


def test_dormant_topics_have_open_entries_and_no_recent_activity():
    entry("a", ["website"], 60)
    entry("b", ["website"], 45)
    done = entry("c", ["website"], 70)
    close(done, 50)
    entry("fresh", ["sport"], 60)
    entry("touched", ["sport"], 3)

    dormant = by_name(payload()["dormant"])

    assert set(dormant) == {"website"}
    assert dormant["website"]["open"] == 2
    assert dormant["website"]["quiet_days"] == 45


def test_a_topic_whose_entries_are_all_done_is_not_dormant():
    item = entry("a", ["fertig"], 90)
    close(item, 80)

    assert payload()["dormant"] == []


def test_kpis_count_active_new_and_dormant():
    entry("a", ["neu"], 1)
    entry("b", ["alt"], 2)
    entry("c", ["alt"], 40)
    entry("d", ["schlaf"], 80)

    kpis = payload()["kpis"]

    assert kpis == {"active": 2, "new": 1, "dormant": 1}


def test_active_topics_are_ordered_by_activity():
    entry("a", ["klein"], 1)
    for n in range(3):
        entry(f"g{n}", ["gross"], n + 1)

    assert [row["tag"] for row in payload()["active"]] == ["gross", "klein"]


def test_the_stats_endpoint_carries_the_topics():
    items_service.create(ItemType.IDEA, "x", tags=["podcast"])

    body = TestClient(create_app()).get("/api/stats", params={"period": "7d"}).json()

    assert body["topics"]["active"][0]["tag"] == "podcast"


def test_tags_always_used_together_are_one_topic():
    entry("a", ["website", "relaunch"], 1)
    entry("b", ["relaunch", "website"], 2)
    entry("c", ["website", "relaunch", "seo"], 3)
    entry("d", ["seo"], 4)

    rows = by_name(payload()["active"])

    assert set(rows) == {"relaunch · website", "seo"}
    assert rows["relaunch · website"]["search"] == "relaunch"
    assert rows["relaunch · website"]["created"] == 3
    assert rows["seo"]["neighbours"] == ["relaunch · website"]
    assert rows["relaunch · website"]["neighbours"] == ["seo"]


def test_a_single_tag_searches_for_itself():
    entry("a", ["kunde"], 1)

    assert payload()["active"][0]["search"] == "kunde"


def test_letting_go_archives_the_open_entries_of_a_topic():
    a = entry("a", ["website"], 60)
    b = entry("b", ["website", "seo"], 50)
    done = entry("c", ["website"], 70)
    close(done, 65)
    other = entry("d", ["seo"], 1)
    note = entry("n", ["website"], 60, ItemType.NOTE)

    archived = topics.let_go("website")

    assert sorted(archived) == sorted([a.id, b.id])
    with session() as s:
        assert s.get(Item, a.id).archived_at is not None
        assert s.get(Item, done.id).archived_at is None
        assert s.get(Item, other.id).archived_at is None
        assert s.get(Item, note.id).archived_at is None


def test_letting_go_folds_spellings_like_the_topics_do():
    a = entry("a", ["Website"], 60)

    assert topics.let_go("website") == [a.id]


def test_an_unknown_or_empty_topic_lets_go_of_nothing():
    entry("a", ["website"], 60)

    assert topics.let_go("garten") == []
    assert topics.let_go("") == []


def test_the_api_lets_go_and_restores():
    a = entry("a", ["website"], 60)
    client = TestClient(create_app())

    response = client.post("/api/topics/let-go", json={"tag": "website"})
    assert response.status_code == 200
    assert response.json() == {"archived": [a.id]}

    restored = client.post("/api/items/restore", json={"ids": [a.id]})
    assert restored.status_code == 200
    assert restored.json() == {"restored": [a.id]}
    with session() as s:
        assert s.get(Item, a.id).archived_at is None


def test_letting_go_and_undoing_leaves_the_topic_asleep():
    """Archive and restore are no activity on the topic: after the undo it is
    exactly as dormant as before."""
    a = entry("a", ["website"], 60)
    client = TestClient(create_app())
    before = payload()["dormant"]

    archived = client.post("/api/topics/let-go", json={"tag": "website"}).json()["archived"]
    client.post("/api/items/restore", json={"ids": archived})

    assert payload()["dormant"] == before
    with session() as s:
        assert s.get(Item, a.id).updated_at == NOW - timedelta(days=60)


# --- the flow: how attention moves over the period -------------------------


def test_the_flow_counts_each_topic_per_bucket():
    entry("a", ["umzug"], 1)
    entry("b", ["umzug"], 1)
    entry("c", ["umzug"], 20)
    entry("d", ["steuer"], 20)

    flow = payload()["flow"]
    series = {row["tag"]: row["values"] for row in flow["series"]}

    assert len(flow["buckets"]) == len(series["umzug"])
    assert sum(series["umzug"]) == 3 and series["umzug"][-1] == 2
    assert sum(series["steuer"]) == 1


def test_the_flow_counts_closing_in_the_bucket_it_happened():
    old = entry("alt", ["garten"], 50)
    close(old, 1)

    series = {row["tag"]: row["values"] for row in payload()["flow"]["series"]}

    assert series["garten"][-1] == 1 and sum(series["garten"]) == 1


def test_the_flow_keeps_the_busiest_topics_and_folds_the_rest():
    for n in range(topics.FLOW_TOPICS + 2):
        for _ in range(n + 1):
            entry(f"e{n}", [f"thema{n}"], 2)

    flow = payload()["flow"]

    assert len(flow["series"]) == topics.FLOW_TOPICS
    assert flow["series"][0]["tag"] == f"thema{topics.FLOW_TOPICS + 1}"
    assert sum(flow["other"]) == 1 + 2  # the two quietest topics
    assert flow["other_topics"] == 2


def test_the_flow_of_a_week_has_one_bucket_per_day():
    entry("a", ["umzug"], 0)

    flow = topics.topics(stats_period.window("7d", NOW), NOW)["flow"]

    assert len(flow["buckets"]) == 7
    assert flow["series"][0]["values"][-1] == 1


# --- waiting: how long intentions wait, per topic ---------------------------


def test_waiting_is_the_median_time_to_done_and_the_median_age_of_what_is_open():
    for created, done in ((10, 8), (12, 6), (20, 2)):  # waited 2, 6, 18 days
        close(entry("d", ["steuer"], created), done)
    entry("o1", ["steuer"], 30)
    entry("o2", ["steuer"], 10)

    row = by_name(payload()["waiting"])["steuer"]

    assert row["done_days"] == 6
    assert row["done_count"] == 3
    assert row["open_days"] == 20
    assert row["open_count"] == 2


def test_waiting_needs_two_entries_on_either_side():
    close(entry("d", ["kunde"], 5), 1)
    entry("o", ["kunde"], 3)

    assert payload()["waiting"] == []


def test_waiting_counts_only_closings_inside_the_period():
    close(entry("alt", ["garten"], 90), 60)
    close(entry("alt2", ["garten"], 80), 50)

    assert payload()["waiting"] == []


def test_waiting_puts_the_longest_wait_first():
    for n in range(2):
        close(entry("a", ["schnell"], 3), 2)
        close(entry("b", ["langsam"], 25), 1)

    assert [row["tag"] for row in payload()["waiting"]] == ["langsam", "schnell"]


# --- the overview's quiet line: one sleeping topic per day ------------------


def test_the_topic_of_the_day_is_a_dormant_one():
    entry("a", ["website"], 60)
    entry("b", ["sport"], 1)

    topic = topics.dormant_of_the_day(NOW)

    assert topic["tag"] == "website" and topic["open"] == 1 and topic["quiet_days"] == 60


def test_without_dormant_topics_there_is_no_topic_of_the_day():
    entry("b", ["sport"], 1)

    assert topics.dormant_of_the_day(NOW) is None


def test_the_topic_of_the_day_turns_daily_and_holds_within_a_day():
    for tag in ("website", "garten", "steuer"):
        entry(tag, [tag], 60)

    days = [topics.dormant_of_the_day(NOW + timedelta(days=n))["tag"] for n in range(3)]
    same_day = topics.dormant_of_the_day(NOW.replace(hour=23))["tag"]

    assert sorted(days) == ["garten", "steuer", "website"]
    assert same_day == days[0]


def test_the_selection_endpoint_carries_the_topic():
    entry("a", ["website"], 60)

    body = TestClient(create_app()).get("/api/selection").json()

    assert body["topic"]["tag"] == "website"


# --- bulk stamps are no activity ------------------------------------------
# Measured on a real database (2026-11-23): 897 of 1364 entries carried an
# updated_at shared by 20 or more entries in the same minute — the mail sync's
# first run and its sends, before E6 kept them out. Nobody edits twenty entries
# in one minute; such a stamp says nothing about a topic.


def _stamp_updated(item: Item, moment: datetime) -> None:
    with session() as s:
        s.get(Item, item.id).updated_at = moment


def test_a_bulk_stamp_does_not_keep_a_topic_awake():
    stamp = NOW - timedelta(days=2)
    sleeping = entry("alt", ["website"], 60)
    _stamp_updated(sleeping, stamp)
    for n in range(topics.BULK_STAMP - 1):
        _stamp_updated(entry(f"x{n}", [f"anderes{n}"], 60), stamp)

    # All twenty topics sleep — the shared stamp woke none of them.
    assert payload()["kpis"]["dormant"] == topics.BULK_STAMP


def test_a_single_edit_still_counts_as_activity():
    edited = entry("alt", ["website"], 60)
    _stamp_updated(edited, NOW - timedelta(days=2))

    assert payload()["dormant"] == []


# --- the coarse lens: the flow by category --------------------------------
# Measured on a real database (2026-11-23): the six busiest tags held 15 % of
# the movement, the six busiest categories 41 %. The categories carry the
# coarse picture; the tags the detail.


def _categorised(title: str, category: str | None, days_ago: int) -> Item:
    item = entry(title, ["x"], days_ago)
    with session() as s:
        s.get(Item, item.id).category = category
    return item


def test_the_category_flow_counts_each_area_per_bucket():
    _categorised("a", "Arbeit", 1)
    _categorised("b", "Arbeit", 20)
    _categorised("c", "Haushalt & Wohnen", 1)

    flow = payload()["flow_categories"]
    series = {row["tag"]: row["values"] for row in flow["series"]}

    assert sum(series["Arbeit"]) == 2 and series["Arbeit"][-1] == 1
    assert series["Arbeit"] is not None and flow["series"][0]["search"] == "Arbeit"
    assert sum(series["Haushalt & Wohnen"]) == 1


def test_shopping_lists_are_no_topic_and_no_area():
    # The user, 2026-12-02: shopping lists are not shown in the topic views —
    # a recipe's list ("Spaghetti Bolognese", 14 items in one go) is no area
    # of attention, and its ingredients are no topics.
    groceries = entry("Hackfleisch", ["hackfleisch"], 1, type=ItemType.SHOPPING_ITEM)
    with session() as s:
        s.get(Item, groceries.id).category = "Spaghetti Bolognese"
    _categorised("a", "Arbeit", 1)

    data = payload()

    assert [row["tag"] for row in data["flow_categories"]["series"]] == ["Arbeit"]
    assert "hackfleisch" not in by_name(data["active"])
    assert "Spaghetti Bolognese" not in [row["tag"] for row in data["waiting_categories"]]


def test_entries_without_a_category_are_counted_apart():
    _categorised("a", None, 1)
    _categorised("b", "Arbeit", 1)

    flow = payload()["flow_categories"]

    assert [row["tag"] for row in flow["series"]] == ["Arbeit"]
    assert sum(flow["uncategorised"]) == 1


def test_calendar_mirrors_are_no_attention():
    """A subscribed calendar is imported in bulk: its created_at is the import,
    not a moment the user turned to anything (208 of the uncategorised entries
    on a real database were such mirrors)."""
    mirror = entry("Jour fixe", ["meeting"], 1, ItemType.APPOINTMENT)
    with session() as s:
        s.get(Item, mirror.id).external_source = "ics"

    data = payload()

    assert data["active"] == []
    assert sum(data["flow_categories"]["uncategorised"]) == 0


# --- review 2026-11-23: waiting on purpose is not sleeping ------------------


def _set(item: Item, **fields) -> None:
    """Write fields without the ORM's onupdate: a test that wants an old
    updated_at must get it (setting it to its current value lets onupdate
    stamp "now" — the same trap as in E4)."""
    from sqlalchemy import update

    fields.setdefault("updated_at", Item.updated_at)
    with session() as s:
        s.execute(update(Item).where(Item.id == item.id).values(**fields))


def test_an_entry_due_later_does_not_make_its_topic_sleep():
    future = entry("Steuererklärung", ["steuer"], 60)
    _set(future, due_at=NOW + timedelta(days=90))

    assert payload()["dormant"] == []


def test_a_snoozed_entry_does_not_make_its_topic_sleep():
    snoozed = entry("irgendwann", ["garten"], 60)
    _set(snoozed, snoozed_until=NOW + timedelta(days=3))

    assert payload()["dormant"] == []


def test_a_sleeping_topic_counts_only_what_really_sleeps():
    entry("vergessen", ["website"], 60)
    later = entry("später", ["website"], 60)
    _set(later, due_at=NOW + timedelta(days=30))

    assert payload()["dormant"][0]["open"] == 1


def test_letting_go_takes_exactly_what_the_sleeping_count_shows():
    sleeping = entry("vergessen", ["website"], 60)
    later = entry("später", ["website"], 60)
    _set(later, due_at=datetime.now() + timedelta(days=30))
    mirror = entry("Termin", ["website"], 60, ItemType.TASK)
    _set(mirror, external_source="ics")

    assert topics.let_go("website") == [sleeping.id]


def test_the_helper_keeps_an_old_entry_asleep():
    """Control for the tests above: the same entry, written by _set without a
    reason to wait, still sleeps."""
    plain = entry("vergessen", ["steuer"], 60)
    _set(plain, priority=None)

    assert [row["tag"] for row in payload()["dormant"]] == ["steuer"]


def test_restore_reports_only_what_was_archived():
    live = entry("lebt", ["x"], 1)
    gone = entry("weg", ["x"], 1)
    items_service.set_archived_quietly(gone.id, True)

    body = TestClient(create_app()).post("/api/items/restore", json={"ids": [live.id, gone.id]}).json()

    assert body == {"restored": [gone.id]}


def test_archiving_quietly_keeps_an_existing_archive_date():
    item = entry("weg", ["x"], 1)
    first = datetime(2026, 10, 1, 9, 0)
    _set(item, archived_at=first)

    assert items_service.set_archived_quietly(item.id, True) is False
    with session() as s:
        assert s.get(Item, item.id).archived_at == first


def test_the_topic_of_the_day_is_not_recomputed_without_a_change(monkeypatch):
    entry("a", ["website"], 60)
    calls = []
    original = topics._collect
    monkeypatch.setattr(topics, "_collect", lambda *a, **k: calls.append(1) or original(*a, **k))
    topics._DAY_CACHE.clear()

    first = topics.dormant_of_the_day(NOW)
    second = topics.dormant_of_the_day(NOW)
    entry("b", ["garten"], 60)
    third = topics.dormant_of_the_day(NOW)

    assert first == second and len(calls) == 2
    assert third is not None


def test_waiting_by_area_uses_the_categories():
    for created, done in ((10, 8), (12, 6), (20, 2)):
        close(_categorised("d", "Arbeit", created), done)
    _categorised("o1", "Arbeit", 30)
    _categorised("o2", "Arbeit", 10)
    _categorised("x", None, 30)
    _categorised("y", None, 30)

    rows = payload()["waiting_categories"]

    assert [row["tag"] for row in rows] == ["Arbeit"]
    assert rows[0]["done_days"] == 6 and rows[0]["open_days"] == 20 and rows[0]["search"] == "Arbeit"


# --- per bucket: what the tiles draw as a line (user wish 2026-11-25) ----------


def _bucket_of(win, moment: datetime) -> int:
    return next(i for i, (start, end) in enumerate(stats_period.bucket_bounds(win)) if start <= moment < end)


def test_every_bucket_counts_the_topics_active_in_it():
    entry("a", ["alt"], 20)
    entry("b", ["jetzt"], 1)
    win = stats_period.window("30d", NOW)

    buckets = payload()["buckets"]

    assert len(buckets) == len(stats_period.bucket_bounds(win))
    assert buckets[_bucket_of(win, NOW - timedelta(days=20))]["active"] == 1
    assert buckets[_bucket_of(win, NOW - timedelta(days=1))]["active"] == 1
    assert sum(b["active"] for b in buckets) == 2


def test_the_new_topics_line_adds_up_to_the_key_figure():
    """Each of the period's new topics counts once, in the bucket its first
    entry of the period arrived in; a topic with entries before the period is
    not new, however quiet its last weeks were."""
    win = stats_period.window("30d", NOW)
    entry("x", ["frisch"], 20)
    entry("y", ["frisch"], 1)
    entry("z", ["auch_neu"], 1)
    entry("a", ["laufend"], 40)
    entry("b", ["laufend"], 1)

    data = payload()

    assert data["kpis"]["new"] == 2
    assert sum(b["new"] for b in data["buckets"]) == 2
    assert data["buckets"][_bucket_of(win, NOW - timedelta(days=20))]["new"] == 1
    assert data["buckets"][_bucket_of(win, NOW - timedelta(days=1))]["new"] == 1


def test_dormant_counts_today_s_sleepers_that_already_slept_at_the_bucket_s_end():
    """Whether a topic slept on a past day depends on states the database does
    not keep the history of; today's sleepers and when they fell asleep it does."""
    entry("a", ["lange"], 80)  # asleep since 59 days ago: in every bucket
    entry("b", ["frisch_eingeschlafen"], 25)  # asleep since 4 days ago: only at the end
    win = stats_period.window("30d", NOW)

    data = payload()
    buckets = data["buckets"]

    assert data["kpis"]["dormant"] == 2
    assert buckets[-1]["dormant"] == 2
    assert buckets[0]["dormant"] == 1
    assert buckets[_bucket_of(win, NOW - timedelta(days=10))]["dormant"] == 1


# --- done and later for a sleeping topic (GUPPI entry 1410, E96) -------------


def test_done_ticks_off_exactly_the_entries_letting_go_would_take():
    a = entry("a", ["website"], 60)
    b = entry("b", ["website", "seo"], 50)
    note = entry("n", ["website"], 60, ItemType.NOTE)
    other = entry("d", ["seo"], 1)

    answered = topics.answer("website", "done")

    assert sorted(row["id"] for row in answered) == sorted([a.id, b.id])
    with session() as s:
        assert s.get(Item, a.id).done and s.get(Item, b.id).done
        assert not s.get(Item, note.id).done and not s.get(Item, other.id).done
        assert s.get(Item, a.id).archived_at is None


def test_later_puts_the_topic_to_rest_for_a_week():
    a = entry("a", ["website"], 60)
    now = datetime.now()

    answered = topics.answer("website", "later", now=now)

    assert [row["id"] for row in answered] == [a.id]
    with session() as s:
        assert s.get(Item, a.id).snoozed_until > now + timedelta(days=6)
    # Snoozed entries wait on purpose: the topic no longer sleeps.
    assert topics.answer("website", "later", now=now) == []


def test_each_answer_carries_the_state_its_undo_writes_back():
    a = entry("a", ["website"], 60)
    with session() as s:
        touched = s.get(Item, a.id).updated_at

    [row] = topics.answer("website", "done")

    assert row["before"]["done"] is False
    assert row["before"]["updated_at"] == touched.isoformat()
    assert items_service.restore_answer_state(a.id, {**row["before"], "updated_at": touched})
    with session() as s:
        restored = s.get(Item, a.id)
        assert not restored.done and restored.updated_at == touched


def test_an_unknown_answer_is_refused():
    entry("a", ["website"], 60)
    import pytest

    with pytest.raises(ValueError):
        topics.answer("website", "archive")


def test_the_answer_route_answers_a_topic():
    a = entry("a", ["website"], 60)
    with TestClient(create_app()) as client:
        response = client.post("/api/topics/answer", json={"tag": "website", "action": "later"})
        assert response.status_code == 200
        assert [row["id"] for row in response.json()["answered"]] == [a.id]
        assert client.post("/api/topics/answer", json={"tag": "website", "action": "explode"}).status_code == 400
