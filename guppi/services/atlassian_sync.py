"""Tasks from Atlassian Cloud: assigned Jira issues and Confluence inline tasks.

Everything assigned to the account and not closed arrives as a task — a Jira
issue whose status category is not "Done", a Confluence task that is not ticked
off. The rules are the ones of the calendar subscription (services/ics_sync.py),
because they are about the same thing: not fighting the user.

* **One issue stays one task.** `(external_source, external_id)` — "jira" plus
  the issue id, "confluence" plus the task id — identifies it. The id, not the
  key: a key changes when an issue moves to another project, the id does not.
  Pulling twice updates; it never duplicates.
* **The source wins on what it owns.** Title, link, due date and priority follow
  the issue. Whether the task is done does not: ticking it off here is local and
  stays local — nothing is written back, so the API token never needs more than
  reading.
* **What the user hid stays hidden.** A task deleted here (archived) is skipped
  from then on, even while the issue is still open.
* **What is closed there is done here.** An issue that leaves the answer is
  looked up once: closed (status category "Done") ticks the task off; assigned
  to someone else, or out of reach, archives it (#1707 — before, every closed
  issue was archived). A Confluence task that leaves is archived. Only for a
  source whose pull succeeded: a Confluence that is down must not empty the
  Confluence tasks, and without the lookup Jira decides nothing that round.
  An issue reopened there while ticked off here stays ticked off, as any task
  ticked off here does.
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import requests
from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority
from guppi.i18n import t
from guppi.services import activity, planner, settings, sync_retry, taxonomy

log = logging.getLogger(__name__)

# What the app calls the two sources in `items.external_source`.
JIRA = "jira"
CONFLUENCE = "confluence"
SOURCES = (JIRA, CONFLUENCE)

# Assigned to the account behind the token, and not in a "done" status —
# whatever the workflow calls its last column.
JQL = "assignee = currentUser() AND statusCategory != Done ORDER BY duedate ASC"

# How often the app pulls on its own when nothing else is set, and the shortest
# interval it accepts: an assignment is not a stock ticker, and Atlassian
# rate-limits a client that asks every few seconds.
DEFAULT_MINUTES = 15
MIN_MINUTES = 5

TIMEOUT_SECONDS = 20
# Pages per source and pull. A few hundred open assignments are a backlog; past
# that, the answer is not a to-do list any more.
MAX_PAGES = 10
PAGE_SIZE = 100

# Jira's priority is a name from a scheme we do not control: the default one is
# English (Highest … Lowest), a site localized in German names it Hoch … Niedrig,
# and a custom scheme invents its own words. Match on the words people use for
# the three levels instead of pinning a list, so "Höchste", "Blocker" or
# "Niedrig" arrives as high/medium/low instead of empty. A word we do not know
# stays empty rather than guessing a level.
_HIGH_WORDS = (
    "high", "hoch", "höchst", "critical", "kritisch", "blocker", "urgent", "dringend", "major",
)
_MEDIUM_WORDS = ("medium", "mittel", "moderate", "normal")
_LOW_WORDS = ("low", "niedrig", "gering", "minor", "trivial")
# Schemes that name the levels by code rather than by word. Matched whole, so a
# stray "p1" in another word cannot pull a priority out of it.
_PRIORITY_CODES = {
    "p0": Priority.HIGH,
    "p1": Priority.HIGH,
    "p2": Priority.MEDIUM,
    "p3": Priority.LOW,
    "p4": Priority.LOW,
}


def _priority(name: str) -> Priority | None:
    """A Jira priority name on the app's three levels."""
    text = (name or "").strip().lower()
    if not text:
        return None
    if text in _PRIORITY_CODES:
        return _PRIORITY_CODES[text]
    # High before low before medium: "Highest" contains "high".
    if any(word in text for word in _HIGH_WORDS):
        return Priority.HIGH
    if any(word in text for word in _LOW_WORDS):
        return Priority.LOW
    if any(word in text for word in _MEDIUM_WORDS):
        return Priority.MEDIUM
    return None


TITLE_LENGTH = 500

# What an imported task is filed under. Set when it arrives (and on a task that
# has none yet); a category changed here is the user's and is not overwritten.
CATEGORY = taxonomy.WORK_CATEGORY


@dataclass
class Config:
    url: str = ""
    email: str = ""
    token: str = ""

    @property
    def is_complete(self) -> bool:
        # Basic auth: the token must never travel over plain http.
        return bool(self.url.lower().startswith("https://") and self.email and self.token)


@dataclass
class Report:
    """What one pull did — the numbers the settings screen shows."""

    created: int = 0
    updated: int = 0
    archived: int = 0
    done: int = 0  # closed there, ticked off here
    skipped: int = 0
    error: str | None = None
    # No source could be reached (no network yet), the first time in a row (E127).
    offline: bool = False
    quiet: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def changed(self) -> int:
        return self.created + self.updated + self.archived + self.done


def config() -> Config:
    """The account as set in the settings. The site without a trailing slash."""
    return Config(
        url=(settings.get("atlassian_url") or "").strip().rstrip("/"),
        email=(settings.get("atlassian_email") or "").strip(),
        token=(settings.get("atlassian_token") or "").strip(),
    )


def interval() -> timedelta:
    """Minutes between two pulls, from the settings; never below MIN_MINUTES."""
    try:
        minutes = int((settings.get("atlassian_sync_minutes") or "").strip())
    except ValueError:
        minutes = DEFAULT_MINUTES
    return timedelta(minutes=max(MIN_MINUTES, minutes))


def is_due(now: datetime | None = None) -> bool:
    """Is a pull due? False while the account is not filled in."""
    if not config().is_complete:
        return False
    now = now or datetime.now()
    try:
        last = datetime.fromisoformat(settings.get("atlassian_last_sync") or "")
    except ValueError:
        return True  # never pulled: go now
    return now - last >= interval() or sync_retry.retry_due("atlassian", now)


def sync_configured(now: datetime | None = None) -> Report:
    """Pull with the account from the settings, and note when and how it went.

    The timestamp is written even when the pull failed: a site that is down is
    retried after the interval, not every minute.
    """
    now = now or datetime.now()
    account = config()
    if not account.is_complete:
        return Report()
    report = sync(account, now)
    settings.set("atlassian_last_sync", now.isoformat())
    settings.set("atlassian_last_error", report.error or "")
    report.quiet = sync_retry.quiet_failure("atlassian", report.offline, now)
    if report.error and not report.quiet:
        activity.record("sync_atlassian", t("activity.atlassian.failed", error=report.error), now)
    elif report.changed:
        activity.record(
            "sync_atlassian",
            t(
                "activity.atlassian",
                created=report.created,
                updated=report.updated,
                archived=report.archived,
                done=report.done,
            ),
            now,
        )
    return report


def sync(account: Config, now: datetime | None = None) -> Report:
    """Pull both sources and reconcile each with the tasks here.

    Failures are reported, never raised — the caller is a background loop. A
    source that failed is left alone; the other one is still applied.
    """
    now = now or datetime.now()
    report = Report()
    errors = []
    offline = []
    client = _client(account)
    sources = ((JIRA, _jira_entries), (CONFLUENCE, _confluence_entries))
    for source, fetch in sources:
        try:
            entries = fetch(client, account.url)
            closed = _jira_closed(client, account.url, _leaving(source, entries)) if source == JIRA else set()
        except Exception as error:  # noqa: BLE001 — network, auth, JSON: all the same to the caller
            log.warning("%s could not be read: %s", source, error)
            errors.append(f"{source}: {type(error).__name__}: {error}")
            offline.append(sync_retry.is_offline(error))
            continue
        newly_done = _apply(source, entries, now, report, closed)
        for item_id in newly_done:
            planner.sync_done(item_id, now)  # a plan whose last open step closed is done
    report.error = "; ".join(errors) or None
    # Offline only when no source answered: one that did proves the network is up.
    report.offline = len(offline) == len(sources) and all(offline)
    return report


# --- reading the two APIs ---------------------------------------------------


def _client(account: Config) -> requests.Session:
    client = requests.Session()
    client.auth = (account.email, account.token)
    client.headers["Accept"] = "application/json"
    return client


def _get(client: requests.Session, url: str, params: dict | None = None) -> dict:
    """One GET, as JSON. The single point the tests replace."""
    response = client.get(url, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def _jira_closed(client: requests.Session, base: str, issue_ids: list[str]) -> set[str]:
    """Of the issues that left the open answer, the ones closed there (status category "Done").

    Asked only for those, so a quiet pull costs no extra request. An issue the
    answer does not carry (deleted, out of reach) is not closed.
    """
    closed: set[str] = set()
    ids = [issue_id for issue_id in issue_ids if issue_id.isdigit()]  # our own ids, but this is JQL
    for start in range(0, len(ids), PAGE_SIZE):
        chunk = ids[start:start + PAGE_SIZE]
        params = {"jql": f"id in ({','.join(chunk)})", "fields": "status", "maxResults": PAGE_SIZE}
        page = _get(client, f"{base}/rest/api/3/search/jql", params)
        for issue in page.get("issues") or []:
            category = (((issue.get("fields") or {}).get("status") or {}).get("statusCategory") or {}).get("key")
            if category == "done":
                closed.add(str(issue.get("id")))
    return closed


def _leaving(source: str, entries: list[dict]) -> list[str]:
    """The ids of this source's visible tasks that the answer no longer carries."""
    seen = {entry["external_id"] for entry in entries}
    with session() as s:
        rows = s.scalars(
            select(Item.external_id).where(
                Item.external_source == source, Item.external_id.is_not(None), Item.archived_at.is_(None)
            )
        ).all()
    return sorted(external_id for external_id in rows if external_id not in seen)


def _jira_entries(client: requests.Session, base: str) -> list[dict]:
    """The open issues assigned to the account, as reconciliation entries."""
    entries = []
    token = None
    for _ in range(MAX_PAGES):
        params = {"jql": JQL, "fields": "summary,duedate,priority", "maxResults": PAGE_SIZE}
        if token:
            params["nextPageToken"] = token
        page = _get(client, f"{base}/rest/api/3/search/jql", params)
        for issue in page.get("issues") or []:
            entry = _jira_entry(issue, base)
            if entry is not None:
                entries.append(entry)
        token = page.get("nextPageToken")
        if page.get("isLast", True) or not token:
            break
    return entries


def _jira_entry(issue: dict, base: str) -> dict | None:
    issue_id = str(issue.get("id") or "").strip()
    key = str(issue.get("key") or "").strip()
    if not issue_id or not key:
        return None
    fields = issue.get("fields") or {}
    summary = str(fields.get("summary") or "").strip() or t("sync.untitled")
    priority_name = str((fields.get("priority") or {}).get("name") or "").strip()
    return {
        "external_id": issue_id,
        "title": f"{key} {summary}"[:TITLE_LENGTH],
        "notes": f"{base}/browse/{key}",
        "due_at": _day(fields.get("duedate")),
        "priority": _priority(priority_name),
    }


def _confluence_entries(client: requests.Session, base: str) -> list[dict]:
    """The open inline tasks assigned to the account, as reconciliation entries."""
    me = _get(client, f"{base}/wiki/rest/api/user/current")
    account_id = str(me.get("accountId") or "").strip()
    if not account_id:
        raise ValueError("the account has no Confluence account id")
    entries = []
    url = f"{base}/wiki/api/v2/tasks"
    params: dict | None = {
        "assigned-to": account_id,
        "status": "incomplete",
        "body-format": "storage",
        "limit": PAGE_SIZE,
    }
    for _ in range(MAX_PAGES):
        page = _get(client, url, params)
        for task in page.get("results") or []:
            entry = _confluence_entry(task, base)
            if entry is not None:
                entries.append(entry)
        following = ((page.get("_links") or {}).get("next") or "").strip()
        if not following:
            break
        # The next link carries its own cursor and parameters, relative to the site.
        url, params = f"{base}{following}", None
    return entries


def _confluence_entry(task: dict, base: str) -> dict | None:
    task_id = str(task.get("id") or "").strip()
    if not task_id:
        return None
    storage = ((task.get("body") or {}).get("storage") or {}).get("value") or ""
    page_id = str(task.get("pageId") or "").strip()
    return {
        "external_id": task_id,
        "title": (_plain(storage) or t("sync.untitled"))[:TITLE_LENGTH],
        "notes": f"{base}/wiki/pages/viewpage.action?pageId={page_id}" if page_id else None,
        "due_at": _moment(task.get("dueAt")),
        "priority": None,
    }


def _plain(storage: str) -> str:
    """The text of a task body in storage format: tags out, entities decoded."""
    text = re.sub(r"<[^>]+>", " ", storage)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _day(raw) -> datetime | None:
    """A Jira due date ("2026-11-12") as the start of that day."""
    try:
        return datetime.combine(date.fromisoformat(str(raw)), time.min) if raw else None
    except ValueError:
        return None


def _moment(raw) -> datetime | None:
    """A Confluence due date — ISO text or epoch milliseconds — in local time.

    The app stores naive local time (db/models.py).
    """
    if raw in (None, ""):
        return None
    try:
        if isinstance(raw, (int, float)):
            value = datetime.fromtimestamp(raw / 1000).astimezone()
        else:
            value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    if value.tzinfo is not None:
        value = value.astimezone().replace(tzinfo=None)
    return value


# --- reconciling with the database -----------------------------------------


def _apply(source: str, entries: list[dict], now: datetime, report: Report, closed: set[str] = frozenset()) -> list[int]:
    """Create, update, tick off and archive so the tasks of one source match its answer.

    `closed`: ids that left the answer because they were closed there. Returns
    the ids of the tasks ticked off now.
    """
    newly_done: list[int] = []
    seen = {entry["external_id"] for entry in entries}
    with session() as s:
        known = {
            item.external_id: item
            for item in s.scalars(
                select(Item).where(Item.external_source == source, Item.external_id.is_not(None))
            ).all()
        }
        for entry in entries:
            existing = known.get(entry["external_id"])
            if existing is None:
                s.add(
                    Item(
                        type=ItemType.TASK,
                        title=entry["title"],
                        notes=entry["notes"],
                        category=CATEGORY,
                        due_at=entry["due_at"],
                        priority=entry["priority"],
                        external_source=source,
                        external_id=entry["external_id"],
                    )
                )
                report.created += 1
                continue
            restored = existing.archived_at is not None and existing.archived_at == existing.sync_archived_at
            if existing.archived_at is not None and not restored:
                # Deleted here, still open there: the user's decision wins.
                report.skipped += 1
                continue
            if restored:
                # Archived by an earlier pull, open there again.
                existing.archived_at = existing.sync_archived_at = None
            changed = _changed(existing, entry) or not existing.category
            if changed:
                existing.category = existing.category or CATEGORY
                existing.title = entry["title"]
                existing.notes = entry["notes"]
                existing.due_at = entry["due_at"]
                existing.priority = entry["priority"]
            if changed or restored:
                report.updated += 1  # once, whether restored, changed or both

        # Closed there: done here. No longer assigned, or out of reach: it leaves the lists.
        for external_id, item in known.items():
            if external_id in seen or item.archived_at is not None:
                continue
            if external_id in closed:
                if not item.done:  # ticked off here already: its own moment stays
                    item.done, item.done_at = True, now
                    report.done += 1
                    s.flush()
                    newly_done.append(item.id)
                continue
            item.archived_at = item.sync_archived_at = now
            report.archived += 1
    return newly_done


def _changed(item: Item, entry: dict) -> bool:
    return (
        item.title != entry["title"]
        or (item.notes or None) != entry["notes"]
        or item.due_at != entry["due_at"]
        or item.priority != entry["priority"]
    )
