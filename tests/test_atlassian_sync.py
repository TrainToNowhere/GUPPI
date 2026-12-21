"""Assigned Jira issues and Confluence tasks: what one pull does to the tasks.

The HTTP layer is replaced by canned answers in the shape the two Atlassian
Cloud APIs give. What is pinned are the rules that make the sync usable: pulling
twice must not duplicate, a task ticked off or deleted here stays that way, an
issue closed there leaves the lists, and a source that failed is left alone.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import requests

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority
from guppi.services import atlassian_sync, settings
from guppi.services import items as items_service

NOW = datetime(2026, 11, 12, 9, 0)
BASE = "https://example.atlassian.net"


def issue(issue_id, key, summary, duedate=None, priority="Medium"):
    return {
        "id": issue_id,
        "key": key,
        "fields": {"summary": summary, "duedate": duedate, "priority": {"name": priority}},
    }


def task(task_id, body, page_id="77", due_at=None):
    return {
        "id": task_id,
        "status": "incomplete",
        "pageId": page_id,
        "dueAt": due_at,
        "body": {"storage": {"value": body}},
    }


class FakeApi:
    """The answers of one site, by path. A path set to an exception raises it."""

    def __init__(self):
        self.issues = [
            issue("10001", "ABC-1", "Angebot prüfen", "2026-11-12", "High"),
            issue("10002", "ABC-2", "Release vorbereiten", None, "Lowest"),
        ]
        self.tasks = [task("501", "<p>Enums &amp; Konstanten <ac:link><ri:user ri:account-id=\"x\"/></ac:link></p>")]
        self.failures: dict[str, Exception] = {}
        self.calls: list[tuple[str, dict | None]] = []
        # The status category of issues that left the open answer: "done" = closed there. An id missing here is
        # one the account can no longer see (deleted, moved out of reach).
        self.categories: dict[str, str] = {}

    def get(self, client, url, params=None):
        self.calls.append((url, params))
        path = url.removeprefix(BASE).split("?")[0]
        if path in self.failures:
            raise self.failures[path]
        if path == "/rest/api/3/search/jql" and params["jql"].startswith("id in ("):
            asked = params["jql"].removeprefix("id in (").removesuffix(")").split(",")
            found = [
                {"id": i, "fields": {"status": {"statusCategory": {"key": self.categories[i]}}}}
                for i in asked if i in self.categories
            ]
            if "/status-lookup" in self.failures:
                raise self.failures["/status-lookup"]
            return {"issues": found, "isLast": True}
        if path == "/rest/api/3/search/jql":
            return {"issues": self.issues, "isLast": True}
        if path == "/wiki/rest/api/user/current":
            return {"accountId": "acc-1"}
        if path == "/wiki/api/v2/tasks":
            return {"results": self.tasks, "_links": {}}
        raise AssertionError(f"unexpected call {url}")


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(atlassian_sync, "_get", fake.get)
    settings.set("atlassian_url", BASE + "/")
    settings.set("atlassian_email", "me@example.org")
    settings.set("atlassian_token", "secret")
    return fake


def imported(source=None):
    with session() as s:
        query = s.query(Item).where(Item.external_source.is_not(None))
        if source:
            query = query.where(Item.external_source == source)
        return sorted(query.all(), key=lambda item: item.external_id)


def test_assigned_issues_and_tasks_arrive_as_tasks(api):
    report = atlassian_sync.sync_configured(NOW)

    assert report.ok and report.created == 3
    jira = imported("jira")
    assert [i.title for i in jira] == ["ABC-1 Angebot prüfen", "ABC-2 Release vorbereiten"]
    assert all(i.type == ItemType.TASK for i in jira)
    assert jira[0].notes == f"{BASE}/browse/ABC-1"
    assert jira[0].due_at == datetime(2026, 11, 12)
    assert [i.priority for i in jira] == [Priority.HIGH, Priority.LOW]
    (confluence,) = imported("confluence")
    assert confluence.title == "Enums & Konstanten"
    assert confluence.notes == f"{BASE}/wiki/pages/viewpage.action?pageId=77"


def test_the_queries_ask_for_open_assigned_entries_only(api):
    atlassian_sync.sync_configured(NOW)

    params = {url.removeprefix(BASE): p for url, p in api.calls}
    assert "assignee = currentUser()" in params["/rest/api/3/search/jql"]["jql"]
    assert "statusCategory != Done" in params["/rest/api/3/search/jql"]["jql"]
    assert params["/wiki/api/v2/tasks"]["assigned-to"] == "acc-1"
    assert params["/wiki/api/v2/tasks"]["status"] == "incomplete"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Highest", Priority.HIGH),
        ("High", Priority.HIGH),
        ("Hoch", Priority.HIGH),
        ("Höchste", Priority.HIGH),
        ("Blocker", Priority.HIGH),
        ("Critical", Priority.HIGH),
        ("Medium", Priority.MEDIUM),
        ("Mittel", Priority.MEDIUM),
        ("Low", Priority.LOW),
        ("Niedrig", Priority.LOW),
        ("Niedrigste", Priority.LOW),
        ("Trivial", Priority.LOW),
        ("P1", Priority.HIGH),
        ("p2", Priority.MEDIUM),
        ("P3", Priority.LOW),
        ("", None),
        ("Keine", None),
    ],
)
def test_a_priority_name_is_mapped_to_a_level(name, expected):
    assert atlassian_sync._priority(name) is expected


def test_a_localized_priority_name_is_adopted(api):
    api.issues[0] = issue("10001", "ABC-1", "Angebot prüfen", "2026-11-12", "Höchste")

    atlassian_sync.sync_configured(NOW)

    assert imported("jira")[0].priority is Priority.HIGH


def test_a_second_pull_creates_nothing_new(api):
    atlassian_sync.sync_configured(NOW)
    report = atlassian_sync.sync_configured(NOW + timedelta(minutes=15))

    assert report.changed == 0
    assert len(imported()) == 3


def test_a_changed_issue_is_updated_in_place(api):
    atlassian_sync.sync_configured(NOW)
    api.issues[0] = issue("10001", "ABC-1", "Angebot final prüfen", "2026-11-14", "Low")

    report = atlassian_sync.sync_configured(NOW)

    assert report.updated == 1
    first = imported("jira")[0]
    assert (first.title, first.due_at, first.priority) == (
        "ABC-1 Angebot final prüfen", datetime(2026, 11, 14), Priority.LOW,
    )


def test_imported_tasks_are_filed_under_work(api):
    atlassian_sync.sync_configured(NOW)
    assert {i.category for i in imported()} == {"Arbeit"}


def test_a_category_changed_here_is_kept(api):
    atlassian_sync.sync_configured(NOW)
    first = imported("jira")[0]
    items_service.update(first.id, category="Software & IT")
    api.issues[0]["fields"]["summary"] = "Angebot prüfen (neu)"

    atlassian_sync.sync_configured(NOW)

    assert items_service.get(first.id).category == "Software & IT"


def test_an_earlier_import_without_category_gets_one(api):
    atlassian_sync.sync_configured(NOW)
    first = imported("jira")[0]
    items_service.update(first.id, category=None)

    atlassian_sync.sync_configured(NOW)

    assert items_service.get(first.id).category == "Arbeit"


def test_ticking_off_here_stays_local(api):
    atlassian_sync.sync_configured(NOW)
    first = imported("jira")[0]
    items_service.set_done(first.id, True)
    api.issues[0]["fields"]["summary"] = "Angebot prüfen (neu)"

    atlassian_sync.sync_configured(NOW)

    item = items_service.get(first.id)
    assert item.done is True
    assert item.title == "ABC-1 Angebot prüfen (neu)"


def test_a_deleted_task_is_not_brought_back(api):
    atlassian_sync.sync_configured(NOW)
    first = imported("jira")[0]
    items_service.archive(first.id)

    report = atlassian_sync.sync_configured(NOW)

    assert report.created == 0 and report.skipped == 1
    assert items_service.get(first.id).archived_at is not None


def test_a_closed_issue_is_done_here_not_archived(api):
    """The user, 07.12.2026 (#1707): closed issues were archived instead of marked done."""
    atlassian_sync.sync_configured(NOW)
    api.issues.pop(0)
    api.categories["10001"] = "done"

    report = atlassian_sync.sync_configured(NOW + timedelta(hours=1))

    assert report.done == 1 and report.archived == 0
    closed = next(i for i in imported("jira") if i.external_id == "10001")
    assert closed.done is True and closed.archived_at is None
    assert closed.done_at == NOW + timedelta(hours=1)


def test_an_issue_no_longer_assigned_leaves_the_lists(api):
    """Open, but someone else's now — or out of reach: not done, so archived as before."""
    atlassian_sync.sync_configured(NOW)
    api.issues.pop(0)
    api.categories["10001"] = "indeterminate"
    api.issues.pop(0)  # 10002: not found at all (deleted)

    report = atlassian_sync.sync_configured(NOW)

    assert report.archived == 2 and report.done == 0
    assert all(i.archived_at is not None and not i.done for i in imported("jira"))


def test_the_status_is_asked_only_for_issues_that_left(api):
    atlassian_sync.sync_configured(NOW)
    atlassian_sync.sync_configured(NOW)

    assert not [params for _, params in api.calls if params and params.get("jql", "").startswith("id in")]

    api.issues.pop(0)
    atlassian_sync.sync_configured(NOW)

    (lookup,) = [params for _, params in api.calls if params and params.get("jql", "").startswith("id in")]
    assert lookup["jql"] == "id in (10001)"


def test_a_failed_status_lookup_leaves_jira_alone(api):
    """Without the status the sync cannot tell closed from reassigned: it decides nothing this time."""
    atlassian_sync.sync_configured(NOW)
    api.issues.pop(0)
    api.failures["/status-lookup"] = requests.ConnectionError("down")

    report = atlassian_sync.sync_configured(NOW)

    assert not report.ok and "jira" in report.error
    assert report.archived == 0 and report.done == 0
    assert all(i.archived_at is None and not i.done for i in imported("jira"))


def test_a_closed_issue_ticked_off_here_already_stays_as_it_is(api):
    atlassian_sync.sync_configured(NOW)
    first = imported("jira")[0]
    items_service.set_done(first.id, True)
    done_at = items_service.get(first.id).done_at
    api.issues.pop(0)
    api.categories["10001"] = "done"

    report = atlassian_sync.sync_configured(NOW)

    assert report.done == 0 and report.archived == 0
    assert items_service.get(first.id).done_at == done_at


def test_a_failed_source_is_left_alone_and_the_other_applied(api):
    atlassian_sync.sync_configured(NOW)
    api.failures["/wiki/api/v2/tasks"] = requests.ConnectionError("down")
    api.issues.append(issue("10003", "ABC-3", "Neu"))

    report = atlassian_sync.sync_configured(NOW)

    assert not report.ok and "confluence" in report.error
    assert report.created == 1 and report.archived == 0
    assert imported("confluence")[0].archived_at is None
    assert settings.get("atlassian_last_error") == report.error


def test_jira_pages_are_followed(api, monkeypatch):
    pages = iter([
        {"issues": [issue("1", "A-1", "eins")], "nextPageToken": "p2", "isLast": False},
        {"issues": [issue("2", "A-2", "zwei")], "isLast": True},
    ])
    tokens = []

    def get(client, url, params=None):
        tokens.append((params or {}).get("nextPageToken"))
        return next(pages)

    monkeypatch.setattr(atlassian_sync, "_get", get)
    entries = atlassian_sync._jira_entries(None, BASE)

    assert [e["external_id"] for e in entries] == ["1", "2"]
    assert tokens == [None, "p2"]


def test_a_confluence_due_date_is_read_as_local_time():
    entry = atlassian_sync._confluence_entry(task("9", "x", due_at="2026-11-12T10:00:00.000Z"), BASE)
    expected = datetime(2026, 11, 12, 10, 0).replace(tzinfo=timezone.utc)
    assert entry["due_at"] == expected.astimezone().replace(tzinfo=None)


def test_imported_tasks_are_not_sent_over_mail():
    from guppi.services import mail_sync

    assert {"jira", "confluence"} <= mail_sync.CALENDAR_SOURCES


def test_nothing_is_due_without_an_account():
    assert atlassian_sync.is_due(NOW) is False
    assert atlassian_sync.sync_configured(NOW).changed == 0


def test_the_interval_comes_from_the_settings(api):
    atlassian_sync.sync_configured(NOW)
    settings.set("atlassian_sync_minutes", "30")

    assert atlassian_sync.is_due(NOW + timedelta(minutes=29)) is False
    assert atlassian_sync.is_due(NOW + timedelta(minutes=30)) is True


@pytest.mark.parametrize("raw, minutes", [("15", 15), ("1", 5), ("", 15), ("abc", 15)])
def test_the_interval_has_a_floor_and_a_default(raw, minutes):
    settings.set("atlassian_sync_minutes", raw)
    assert atlassian_sync.interval() == timedelta(minutes=minutes)


def test_a_failed_pull_still_waits_for_the_interval(api):
    api.failures["/rest/api/3/search/jql"] = requests.ConnectionError("down")
    atlassian_sync.sync_configured(NOW)

    assert atlassian_sync.is_due(NOW + timedelta(minutes=1)) is False


def test_an_issue_the_sync_archived_comes_back_when_it_reappears(api):
    atlassian_sync.sync_configured(NOW)
    gone = api.issues.pop(0)
    atlassian_sync.sync_configured(NOW)
    assert [i.external_id for i in imported("jira") if i.archived_at is None] == ["10002"]

    api.issues.insert(0, gone)
    report = atlassian_sync.sync_configured(NOW)

    assert report.created == 0
    assert report.updated == 1  # restoring alone still counts, once
    assert sorted(i.external_id for i in imported("jira") if i.archived_at is None) == ["10001", "10002"]


def test_a_restored_issue_with_new_content_counts_once(api):
    atlassian_sync.sync_configured(NOW)
    gone = api.issues.pop(0)
    atlassian_sync.sync_configured(NOW)

    api.issues.insert(0, issue("10001", "ABC-1", "Angebot final prüfen", "2026-11-14", "Low"))
    report = atlassian_sync.sync_configured(NOW)

    assert gone["id"] == "10001"
    assert report.updated == 1


def test_an_issue_the_user_archived_after_the_sync_stays_hidden(api):
    atlassian_sync.sync_configured(NOW)
    gone = api.issues.pop(0)
    atlassian_sync.sync_configured(NOW)
    archived = next(i for i in imported("jira") if i.external_id == "10001")
    items_service.archive(archived.id)  # the user archives what is already archived

    api.issues.insert(0, gone)
    atlassian_sync.sync_configured(NOW)

    assert items_service.get(archived.id).archived_at is not None


def test_a_site_that_cannot_be_reached_at_all_is_retried_quietly(api):
    """Both sources down with a connection error: the network is not up yet (E127)."""
    api.failures["/rest/api/3/search/jql"] = requests.ConnectionError("down")
    api.failures["/wiki/api/v2/tasks"] = requests.ConnectionError("down")

    first = atlassian_sync.sync_configured(NOW)
    assert first.quiet
    assert atlassian_sync.is_due(NOW + timedelta(minutes=1)) is True

    assert atlassian_sync.sync_configured(NOW + timedelta(minutes=4)).quiet  # a network late by minutes (E186)

    late = atlassian_sync.sync_configured(NOW + timedelta(minutes=5))
    assert not late.quiet
    assert atlassian_sync.is_due(NOW + timedelta(minutes=6)) is False


def test_one_source_reached_means_the_network_is_up(api):
    api.failures["/rest/api/3/search/jql"] = requests.ConnectionError("down")

    assert not atlassian_sync.sync_configured(NOW).quiet
