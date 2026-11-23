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
