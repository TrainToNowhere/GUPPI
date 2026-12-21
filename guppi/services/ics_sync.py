"""Appointments from an external calendar, pulled in as an ICS subscription.

Outlook (and Nextcloud, Google, iCloud, Fastmail …) can publish a calendar as
one `.ics` URL. This module reads that URL — or a local file, so the same code
serves a manual export — and turns the events inside a rolling window into
appointments. Any number of calendars can be subscribed (the setting
`ics_subscriptions`, a JSON list); each one files under its own category.

Three rules decide what a pull does, and all three are about not fighting the
user:

* **An imported appointment stays one appointment.** `(external_source,
  external_id)` identifies an occurrence — the subscription's id, then the
  calendar's `UID` plus its `RECURRENCE-ID` ("2/uid@2026-11-03"), so a moved
  occurrence of a series keeps its identity and the *series* is expanded here
  rather than re-implemented. Pulling twice updates; it never duplicates, and
  one calendar never touches another one's appointments.
* **What the user hid stays hidden.** An appointment deleted here (the ✕ in the
  week, services/items.py "deleting means archiving") is skipped from then on.
  A sync that resurrects what was just deleted is a sync nobody keeps switched
  on.
* **What the calendar no longer has, the week no longer shows.** Occurrences
  that disappeared from the feed are archived — but only inside the window that
  was actually pulled: outside it nothing is known, and archiving on "not seen"
  would empty the whole year on the first run.

The subscription is one-way by nature. What is created here is not written back,
and the ICS file is a snapshot: cancellations arrive as `STATUS:CANCELLED`, not
as silence.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlparse

import requests
from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.i18n import t
from guppi.services import activity, settings, sync_retry, taxonomy

log = logging.getLogger(__name__)

# What the app calls this source in `items.external_source`.
SOURCE = "ics"
# The settings key holding the subscriptions: [{"id": "1", "url": "...", "category": "Arbeit"}, ...].
SETTING = "ics_subscriptions"


@dataclass(frozen=True)
class Subscription:
    """One subscribed calendar: where it is, the appointment category it files under ("Arbeit" for the work
    calendar, the user 2026-12-02; empty for none), and the id that keeps its appointments apart."""

    id: str
    url: str
    category: str = ""

    @property
    def prefix(self) -> str:
        return f"{self.id}/"

    def filed_under(self) -> str | None:
        """The category as it stands in the list now, or None — also for a name no longer in it."""
        return taxonomy.resolve_category(self.category, taxonomy.APPOINTMENT) if self.category else None

# The window a pull looks at. Backwards a little, so an appointment that just
# started does not vanish; forwards far enough that "the week after next" is
# filled, without importing a decade of recurring series into the database.
LOOKBACK = timedelta(days=7)
HORIZON = timedelta(days=90)

# A published calendar is a few hundred kilobytes; anything past this is not one.
MAX_BYTES = 20 * 1024 * 1024
TIMEOUT_SECONDS = 20


@dataclass
class Report:
    """What one pull did — the number a settings screen shows."""

    created: int = 0
    updated: int = 0
    archived: int = 0
    skipped: int = 0
    events: int = 0
    error: str | None = None
    # Nothing could be reached (no network yet), and this is the first time in a row:
    # no history line, no notice, another try in a minute (sync_retry, E127).
    offline: bool = False
    quiet: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def changed(self) -> int:
        return self.created + self.updated + self.archived


# How often the app pulls on its own. A calendar is not a stock ticker; a
# quarter of an hour is below the interval Outlook's own published feeds use.
SYNC_EVERY = timedelta(minutes=15)


def subscriptions() -> list[Subscription]:
    """The subscribed calendars, in the order the settings list them. A hand-broken setting reads as none."""
    try:
        rows = json.loads(settings.get(SETTING) or "[]")
    except ValueError:
        return []
    found = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        key, url = str(row.get("id") or "").strip(), str(row.get("url") or "").strip()
        if key and url:
            found.append(Subscription(key, url, str(row.get("category") or "").strip()))
    return found


def save_subscriptions(rows: list[dict], now: datetime | None = None) -> list[Subscription]:
    """Store the list the settings page sends, in its order.

    A row without an address is dropped; one without a known id is new and gets an id never given before — a
    removed calendar's archived appointments keep theirs, and a new one must not adopt them. A subscription that is
    gone takes its appointments along: archived, like a calendar that deleted them.
    """
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected a list of subscriptions")
    now = now or datetime.now()
    before = {subscription.id: subscription for subscription in subscriptions()}
    next_id = _highest_id(before) + 1
    kept: list[Subscription] = []
    for row in rows:
        url = str(row.get("url") or "").strip()
        if not url:
            continue
        category_name = str(row.get("category") or "").strip()
        if category_name and taxonomy.resolve_category(category_name, taxonomy.APPOINTMENT) is None:
            raise ValueError("not an appointment category")
        key = str(row.get("id") or "").strip()
        if key not in before or any(subscription.id == key for subscription in kept):
            key, next_id = str(next_id), next_id + 1
        kept.append(Subscription(key, url, category_name))
    settings.set(SETTING, json.dumps([vars(subscription) for subscription in kept]))
    gone = set(before) - {subscription.id for subscription in kept}
    if gone:
        _archive_subscriptions(gone, now)
    return kept


def _highest_id(current: dict[str, Subscription]) -> int:
    """The highest id in the list or in any stored appointment's external id."""
    with session() as s:
        stored = s.scalars(
            select(Item.external_id).where(Item.external_source == SOURCE, Item.external_id.is_not(None))
        ).all()
    numbers = [key for key in current] + [external_id.split("/", 1)[0] for external_id in stored if "/" in external_id]
    return max((int(number) for number in numbers if number.isdigit()), default=0)


def _archive_subscriptions(ids: set[str], now: datetime) -> None:
    with session() as s:
        for item in s.scalars(
            select(Item).where(Item.external_source == SOURCE, Item.archived_at.is_(None), Item.external_id.is_not(None))
        ).all():
            if item.external_id.split("/", 1)[0] in ids:
                # The user's decision, not a pull's: a pull still running for this calendar must not take it for
                # "archived by an earlier pull, back in the feed" and restore it.
                item.archived_at = now


def is_due(now: datetime | None = None) -> bool:
    """Is a pull due? False when nothing is subscribed."""
    if not subscriptions():
        return False
    now = now or datetime.now()
    try:
        last = datetime.fromisoformat(settings.get("ics_last_sync") or "")
    except ValueError:
        return True  # never pulled (or a hand-edited row): go now
    return now - last >= SYNC_EVERY or sync_retry.retry_due("ics", now)


def sync_configured(now: datetime | None = None) -> Report:
    """Pull whatever the settings subscribe to, and note when it happened.

    The timestamp is written even when the pull failed: a feed that is down
    must be retried in fifteen minutes, not every minute for the rest of the
    afternoon.
    """
    now = now or datetime.now()
    subscribed = subscriptions()
    if not subscribed:
        return Report()
    report = Report()
    errors, all_offline = [], True
    for subscription in subscribed:
        # One calendar that is down does not keep the others from being pulled.
        part = sync(subscription, now, only_if_listed=True)
        for count in ("created", "updated", "archived", "skipped", "events"):
            setattr(report, count, getattr(report, count) + getattr(part, count))
        if part.error:
            errors.append(f"{_where(subscription.url)}: {part.error}" if len(subscribed) > 1 else part.error)
            all_offline = all_offline and part.offline
    report.error = "; ".join(errors) or None
    report.offline = bool(errors) and all_offline
    settings.set("ics_last_sync", now.isoformat())
    report.quiet = sync_retry.quiet_failure("ics", report.offline, now)
    if report.error and not report.quiet:
        activity.record("sync_ics", t("activity.ics.failed", error=report.error), now)
    elif report.changed:
        activity.record(
            "sync_ics",
            t(
                "activity.ics",
                created=report.created,
                updated=report.updated,
                archived=report.archived,
            ),
            now,
        )
    return report


def sync(subscription: Subscription, now: datetime | None = None, *, only_if_listed: bool = False) -> Report:
    """Pull one calendar and reconcile it with its appointments here.

    Its `url` is an http(s) URL or a path to an `.ics` file. `only_if_listed`: write nothing when the subscription
    left the settings while its feed was read (the settings' own pull). Returns a Report;
    failures are reported, never raised — the caller is a background loop and a
    calendar that is temporarily unreachable must not stop the app.
    """
    now = now or datetime.now()
    report = Report()
    source = subscription.url
    try:
        raw = _read(source)
    except Exception as error:  # noqa: BLE001 — network, disk, DNS: all the same to the caller
        report.error = _redacted(f"{type(error).__name__}: {error}", source)
        report.offline = sync_retry.is_offline(error)
        log.warning("calendar %s could not be read: %s", _where(source), report.error)
        return report

    try:
        events = _events(raw, now - LOOKBACK, now + HORIZON, report)
    except Exception as error:  # noqa: BLE001 — a feed the parser chokes on
        report.error = _redacted(f"{type(error).__name__}: {error}", source)
        log.warning("calendar %s could not be parsed: %s", _where(source), report.error)
        return report
    report.events = len(events)
    for event in events:
        event["external_id"] = subscription.prefix + event["external_id"]
    _apply(events, now, report, subscription, only_if_listed)
    return report


# --- reading the feed -------------------------------------------------------


def _normalize_url(source: str) -> str:
    """Outlook and others share their feed as webcal://; requests needs https."""
    trimmed = source.strip()
    if trimmed.lower().startswith(("webcal://", "webcals://")):
        return "https://" + trimmed.split("://", 1)[1]
    return trimmed


def _headers() -> dict[str, str]:
    """A browser-like identity.

    Outlook answers a bare requests client with an error page often enough that
    the default "python-requests/…" user agent is not worth keeping: the public
    feed is a normal HTTPS document and should be asked for as one.
    """
    return {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) GUPPI/1.0",
        "Accept": "text/calendar, text/plain;q=0.9, */*;q=0.1",
    }


def _where(source: str) -> str:
    """What a log line may say about a calendar: its host, or a file's name.

    A subscribed calendar's address is a key — whoever has it can read the
    calendar — and it stood in full in the log, token and all (2026-11-24).
    """
    url = _normalize_url(source)
    if url.startswith(("http://", "https://")):
        return urlparse(url).hostname or "calendar"
    return Path(source).name


def _redacted(text: str, source: str) -> str:
    """An error text without the calendar's address: requests repeats the path
    ("Max retries exceeded with url: /owa/calendar/<token>/calendar.ics")."""
    url = _normalize_url(source)
    parsed = urlparse(url)
    secrets = [url, source, parsed.path + (f"?{parsed.query}" if parsed.query else ""), parsed.path]
    # Short parts would shred the message ("x" everywhere); an address is never that short.
    for part in sorted({part for part in secrets if len(part) >= 4}, key=len, reverse=True):
        text = text.replace(part, "/…")
    # requests re-encodes what it sends ("a b" → "a%20b", "@" → "%40"), so the
    # stored form no longer matches: whatever follows "url:" goes too.
    return re.sub(r"(url:\s*)\S+", r"\1/…", text)


def _read(source: str) -> bytes:
    """The .ics itself — from the web, or from a file next to the database.

    A path is supported on purpose: an exported calendar is the same format, and
    it lets the whole pipeline be tested without a network.
    """
    source = _normalize_url(source)
    if source.startswith(("http://", "https://")):
        with requests.get(
            source,
            timeout=TIMEOUT_SECONDS,
            stream=True,
            headers=_headers(),
        ) as response:
            response.raise_for_status()
            content = response.raw.read(MAX_BYTES + 1, decode_content=True)
        if len(content) > MAX_BYTES:
            raise ValueError("larger than 20 MB — that is not a calendar")
        if b"BEGIN:VCALENDAR" not in content.upper() and b"BEGIN:VEVENT" not in content.upper():
            raise ValueError("the response is not an iCalendar feed (login or error page?)")
        return content
    return Path(source).expanduser().read_bytes()


def _events(raw: bytes, start: datetime, end: datetime, report: Report) -> list[dict]:
    """The events of the window, as plain dicts.

    Series are expanded here (`recurring_ical_events`), which is why the app
    does not need its own RRULE engine — and why a single occurrence that was
    moved in the calendar arrives as its own event with its own time.
    """
    import icalendar
    import recurring_ical_events

    try:
        calendar = icalendar.Calendar.from_ical(raw)
    except Exception as error:  # noqa: BLE001 — a broken feed is a report, not a crash
        report.error = f"not an iCalendar file: {type(error).__name__}: {error}"
        return []

    parsed: list[dict] = []
    for occurrence in recurring_ical_events.of(calendar).between(start, end):
        event = _event(occurrence, report)
        if event is not None:
            parsed.append(event)
    return parsed


def _event(occurrence, report: Report) -> dict | None:
    """One VEVENT as the dict the reconciliation needs, or None if unusable."""
    uid = str(occurrence.get("UID") or "").strip()
    start = occurrence.get("DTSTART")
    if not uid or start is None:
        report.skipped += 1
        return None

    # Every occurrence carries its RECURRENCE-ID, generated ones included —
    # that is the stable half of the identity: a moved occurrence keeps its
    # slot, so it updates the row it already has instead of adding a second.
    recurrence_id = occurrence.get("RECURRENCE-ID")
    external_id = f"{uid}@{_identity(recurrence_id.dt if recurrence_id else start.dt)}"

    cancelled = str(occurrence.get("STATUS") or "").upper() == "CANCELLED"
    if cancelled:
        # Not an error: it is how a calendar says "this one is off", and the
        # occurrence has to be absent from the reconciliation to be archived.
        return {"external_id": external_id, "cancelled": True}

    title = str(occurrence.get("SUMMARY") or "").strip() or _fallback_title()
    start_dt, all_day = _moment(start.dt)
    if start_dt is None:
        report.skipped += 1
        return None
    return {
        "external_id": external_id,
        "title": title,
        "notes": _notes(occurrence),
        "due_at": start_dt,
        "end_at": _end(occurrence, start_dt, all_day),
        "all_day": all_day,
        "cancelled": False,
    }


def _identity(value) -> str:
    """A datetime (or date) as the stable tail of an external id."""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _moment(value) -> tuple[datetime | None, bool]:
    """When it starts, and whether it lasts the day rather than an hour.

    The app stores naive local time (db/models.py), so a timezone-aware value
    out of the feed is converted to local time first — a meeting at 10:00
    Berlin time must read 10:00 here, not 08:00 UTC.
    """
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone().replace(tzinfo=None)
        return value, False
    if isinstance(value, date):
        return datetime.combine(value, time.min), True
    return None, False


def _end(occurrence, start: datetime, all_day: bool) -> datetime | None:
    """When it ends — from DTEND, DURATION, or the day after for all-day."""
    end = occurrence.get("DTEND")
    if end is not None:
        value, _ = _moment(end.dt)
        return value
    duration = occurrence.get("DURATION")
    if duration is not None:
        try:
            return start + duration.dt
        except TypeError:  # a broken DURATION must not cost the appointment
            return None
    return start + timedelta(days=1) if all_day else None


def _notes(occurrence) -> str | None:
    """Location and description, the two things worth keeping of an event."""
    parts = []
    location = str(occurrence.get("LOCATION") or "").strip()
    if location:
        parts.append(location)
    description = str(occurrence.get("DESCRIPTION") or "").strip()
    if description:
        parts.append(description)
    return "\n\n".join(parts) if parts else None


def _fallback_title() -> str:
    from guppi.i18n import t

    return t("sync.untitled")


# --- reconciling with the database -----------------------------------------


def _apply(
    events: list[dict], now: datetime, report: Report, subscription: Subscription, only_if_listed: bool
) -> None:
    """Create, update and archive so this subscription's appointments match what its feed said."""
    seen = {event["external_id"] for event in events if not event.get("cancelled")}
    window_start = now - LOOKBACK
    window_end = now + HORIZON

    filed_under = subscription.filed_under()
    if only_if_listed and subscription.id not in {current.id for current in subscriptions()}:
        return  # removed while its feed was being read: nothing of it comes back
    with session() as s:
        known = {
            item.external_id: item
            for item in s.scalars(
                select(Item).where(
                    Item.external_source == SOURCE,
                    Item.external_id.startswith(subscription.prefix, autoescape=True),
                )
            ).all()
        }

        for event in events:
            existing = known.get(event["external_id"])
            if event.get("cancelled"):
                # A cancelled occurrence is "not in the feed" as far as the
                # week is concerned; the archive pass below takes it out.
                continue
            if existing is None:
                item = Item(
                    type=ItemType.APPOINTMENT,
                    title=event["title"],
                    notes=event["notes"],
                    due_at=event["due_at"],
                    end_at=event["end_at"],
                    all_day=event["all_day"],
                    external_source=SOURCE,
                    external_id=event["external_id"],
                    category=filed_under,
                )
                s.add(item)
                report.created += 1
                continue
            restored = existing.archived_at is not None and existing.archived_at == existing.sync_archived_at
            if existing.archived_at is not None and not restored:
                # Deleted here, still in the calendar: the user's decision wins.
                report.skipped += 1
                continue
            if restored:
                # Archived by an earlier pull, back in the calendar.
                existing.archived_at = existing.sync_archived_at = None
            changed = _changed(existing, event)
            if changed:
                existing.title = event["title"]
                existing.notes = event["notes"]
                existing.due_at = event["due_at"]
                existing.end_at = event["end_at"]
                existing.all_day = event["all_day"]
            if changed or restored:
                report.updated += 1  # once, whether restored, changed or both

        # Gone from the feed, and inside the window that was pulled: archive.
        # Outside it nothing was asked, so nothing is concluded.
        for external_id, item in known.items():
            if filed_under and not item.category and item.archived_at is None:
                # Pulled before the setting, or past the feed's lookback: the calendar's category. One the user
                # gave stays.
                item.category = filed_under
            if external_id in seen or item.archived_at is not None:
                continue
            if item.due_at is None or not (window_start <= item.due_at <= window_end):
                continue
            item.archived_at = item.sync_archived_at = now
            report.archived += 1


def _changed(item: Item, event: dict) -> bool:
    return (
        item.title != event["title"]
        or (item.notes or None) != event["notes"]
        or item.due_at != event["due_at"]
        or item.end_at != event["end_at"]
        or bool(item.all_day) != event["all_day"]
    )
