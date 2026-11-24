"""The calendar subscription: what one pull does to the week.

The fixture is a small Outlook-shaped feed: a weekly series, one occurrence of
it moved, an all-day event, and a cancelled one. What is pinned is the set of
rules that decide whether a subscription is usable at all — pulling twice must
not duplicate, a deleted appointment must stay deleted, and something that
vanished from the feed must leave the week — plus the fact that it all works
against a local file, without a network.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from guppi.db.engine import session

from guppi.db.models import Item, ItemType
from guppi.services import ics_sync
from guppi.services import items as items_service
from guppi.services import settings

# Before the series starts, so the 24-hour hide rule for past appointments
# cannot make a perfectly imported one invisible to the test.
NOW = datetime(2026, 10, 20, 12, 0)

FEED = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Outlook//DE
BEGIN:VEVENT
UID:serie-1
SUMMARY:Wochenmeeting
LOCATION:Raum 3
DESCRIPTION:Agenda im Wiki
DTSTART;TZID=Europe/Berlin:20261027T100000
DTEND;TZID=Europe/Berlin:20261027T110000
RRULE:FREQ=WEEKLY;BYDAY=TU;COUNT=5
END:VEVENT
BEGIN:VEVENT
UID:serie-1
RECURRENCE-ID;TZID=Europe/Berlin:20261103T100000
SUMMARY:Wochenmeeting (verschoben)
DTSTART;TZID=Europe/Berlin:20261103T140000
DTEND;TZID=Europe/Berlin:20261103T150000
END:VEVENT
BEGIN:VEVENT
UID:ganztag-1
SUMMARY:Urlaub
DTSTART;VALUE=DATE:20261102
DTEND;VALUE=DATE:20261103
END:VEVENT
BEGIN:VEVENT
UID:abgesagt-1
SUMMARY:Kundentermin
DTSTART;TZID=Europe/Berlin:20261105T090000
DTEND;TZID=Europe/Berlin:20261105T093000
STATUS:CANCELLED
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture
def feed(tmp_path):
    """The subscription, as a path — the same format the URL would deliver."""

    def write(text: str = FEED):
        path = tmp_path / "calendar.ics"
        path.write_text(text, encoding="utf-8")
        return str(path)

    return write


def _appointments() -> list[Item]:
    # At the fixture's date: list_active hides appointments that are more than a
    # day past, and the series starts before "now".
    return items_service.list_active(ItemType.APPOINTMENT, now=NOW)


def _all_appointments() -> list[Item]:
    with session() as s:
        rows = list(s.scalars(select(Item).where(Item.external_source == "ics")).all())
        s.expunge_all()
    return rows


def test_outlook_webcal_links_are_fetched_over_https():
    assert ics_sync._normalize_url(
        "webcal://outlook.office365.com/owa/calendar/abc/calendar.ics"
    ) == "https://outlook.office365.com/owa/calendar/abc/calendar.ics"
    assert ics_sync._normalize_url("  https://example.com/a.ics  ") == "https://example.com/a.ics"


# --- what a pull brings in --------------------------------------------------


def test_a_pull_brings_the_series_the_moved_occurrence_and_the_all_day_event(feed):
    report = ics_sync.sync(feed(), NOW)

    assert report.ok
    assert report.created == 6  # 5 series occurrences + the all-day event
    titles = [item.title for item in _appointments()]
    # 27.10., 10., 17. und 24.11. tragen den Serientitel; der 3.11. wurde im
    # Kalender verschoben und hat einen eigenen.
    assert titles.count("Wochenmeeting") == 4
    assert "Wochenmeeting (verschoben)" in titles
    assert "Urlaub" in titles


def test_a_cancelled_event_is_not_imported(feed):
    ics_sync.sync(feed(), NOW)

    assert "Kundentermin" not in [item.title for item in _appointments()]


def test_an_all_day_event_is_marked_and_not_stored_as_midnight(feed):
    ics_sync.sync(feed(), NOW)

    holiday = next(item for item in _appointments() if item.title == "Urlaub")
    assert holiday.all_day is True
    assert holiday.due_at == datetime(2026, 11, 2, 0, 0)


def test_location_and_description_are_kept(feed):
    ics_sync.sync(feed(), NOW)

    meeting = next(item for item in _appointments() if item.title == "Wochenmeeting")
    assert "Raum 3" in meeting.notes
    assert "Agenda im Wiki" in meeting.notes


def test_the_moved_occurrence_keeps_the_time_the_calendar_gave_it(feed):
    """A moved occurrence of a series is its own appointment, not the slot."""
    ics_sync.sync(feed(), NOW)

    moved = next(item for item in _appointments() if item.title.startswith("Wochenmeeting (ver"))
    assert moved.due_at == datetime(2026, 11, 3, 14, 0)
    assert moved.end_at == datetime(2026, 11, 3, 15, 0)


# --- pulling twice ----------------------------------------------------------


def test_a_second_pull_creates_nothing_new(feed):
    source = feed()
    ics_sync.sync(source, NOW)

    report = ics_sync.sync(source, NOW)

    assert (report.created, report.updated, report.archived) == (0, 0, 0)
    assert len(_appointments()) == 6


def test_a_changed_event_is_updated_in_place(feed):
    source = feed()
    ics_sync.sync(source, NOW)
    before = next(item for item in _appointments() if item.title == "Wochenmeeting")

    report = ics_sync.sync(feed(FEED.replace("SUMMARY:Wochenmeeting\n", "SUMMARY:Wochenmeeting neu\n")), NOW)

    after = items_service.get(before.id)
    assert report.updated >= 1
    assert after.title == "Wochenmeeting neu"
    assert len(_appointments()) == 6  # ... and not one more


# --- what the user did here -------------------------------------------------


def test_a_deleted_import_is_not_brought_back(feed):
    """Deleting here means archiving; the next pull must respect that."""
    source = feed()
    ics_sync.sync(source, NOW)
    meeting = next(item for item in _appointments() if item.title == "Wochenmeeting")
    items_service.archive(meeting.id)

    report = ics_sync.sync(source, NOW)

    assert report.skipped >= 1
    assert items_service.get(meeting.id).archived_at is not None


def test_an_event_that_left_the_feed_leaves_the_week(feed):
    source = feed()
    ics_sync.sync(source, NOW)
    assert len(_appointments()) == 6

    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    report = ics_sync.sync(feed(without_holiday), NOW)

    assert report.archived == 1
    assert "Urlaub" not in [item.title for item in _appointments()]


def test_a_cancelled_occurrence_is_archived_too(feed):
    """Cancelling is how a calendar says "off", not how it stays silent."""
    source = feed()
    ics_sync.sync(source, NOW)
    assert "Kundentermin" not in [item.title for item in _appointments()]
    # ... and when it was imported before the cancellation arrived:
    with_cancelled = FEED.replace("STATUS:CANCELLED\n", "")
    ics_sync.sync(feed(with_cancelled), NOW)
    assert "Kundentermin" in [item.title for item in _appointments()]

    ics_sync.sync(feed(), NOW)  # the feed again, now with STATUS:CANCELLED

    assert "Kundentermin" not in [item.title for item in _appointments()]


def test_nothing_outside_the_window_is_archived(feed):
    """A pull only looks at its window; what it never saw stays untouched."""
    old = items_service.create(
        ItemType.APPOINTMENT,
        "Weit in der Zukunft",
        due_at=NOW + timedelta(days=200),
    )
    items_service.update(old.id, external_source=ics_sync.SOURCE, external_id="alt@2027-05-17")

    report = ics_sync.sync(feed(), NOW)

    assert report.archived == 0
    assert items_service.get(old.id).archived_at is None


# --- failures are reports, not exceptions ----------------------------------


def test_an_unreachable_subscription_reports_instead_of_raising(tmp_path):
    report = ics_sync.sync(str(tmp_path / "gibtsnicht.ics"), NOW)

    assert not report.ok
    assert "FileNotFoundError" in report.error


def test_something_that_is_not_a_calendar_reports_instead_of_raising(feed):
    report = ics_sync.sync(feed("das ist kein ical"), NOW)

    assert not report.ok


def test_an_event_without_a_uid_is_skipped_and_the_rest_arrives(feed):
    no_uid = FEED.replace("BEGIN:VEVENT\nUID:ganztag-1", "BEGIN:VEVENT\nUID:")

    report = ics_sync.sync(feed(no_uid), NOW)

    assert report.ok
    assert report.skipped == 1
    assert "Urlaub" not in [item.title for item in _appointments()]
    assert "Wochenmeeting" in [item.title for item in _appointments()]


def test_a_feed_the_parser_cannot_read_reports_instead_of_raising(feed):
    """Half a calendar is worse than none: it is reported, not half imported."""
    without_start = FEED.replace(
        "DTSTART;TZID=Europe/Berlin:20261105T090000\nDTEND;TZID=Europe/Berlin:20261105T093000\n", ""
    )

    report = ics_sync.sync(feed(without_start), NOW)

    assert not report.ok
    assert _appointments() == []  # nothing half-imported


# --- the trigger ------------------------------------------------------------


def test_nothing_is_due_without_a_subscription():
    assert ics_sync.is_due(NOW) is False


def test_the_first_pull_after_subscribing_is_due_at_once(feed):
    settings.set("ics_url", feed())

    assert ics_sync.is_due(NOW) is True


def test_a_pull_is_due_every_fifteen_minutes(feed):
    settings.set("ics_url", feed())
    settings.set("ics_last_sync", NOW.isoformat())

    assert ics_sync.is_due(NOW + timedelta(minutes=14)) is False
    assert ics_sync.is_due(NOW + timedelta(minutes=15)) is True


def test_a_failed_pull_still_waits_fifteen_minutes(feed, tmp_path):
    """A feed that is down must be retried in a quarter of an hour, not every
    minute for the rest of the afternoon."""
    settings.set("ics_url", str(tmp_path / "kaputt.ics"))

    report = ics_sync.sync_configured(NOW)

    assert not report.ok
    assert ics_sync.is_due(NOW + timedelta(minutes=1)) is False
    assert ics_sync.is_due(NOW + timedelta(minutes=15)) is True


def test_the_configured_pull_remembers_when_it_ran(feed):
    settings.set("ics_url", feed())

    ics_sync.sync_configured(NOW)

    assert settings.get("ics_last_sync") == NOW.isoformat()
    assert len(_appointments()) == 6


def test_an_event_the_sync_archived_comes_back_when_the_feed_has_it_again(feed):
    source = feed()
    ics_sync.sync(source, NOW)
    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    ics_sync.sync(feed(without_holiday), NOW)
    assert "Urlaub" not in [item.title for item in _appointments()]

    ics_sync.sync(feed(), NOW)

    assert "Urlaub" in [item.title for item in _appointments()]


def test_a_restored_event_with_new_content_counts_once(feed):
    ics_sync.sync(feed(), NOW)
    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    ics_sync.sync(feed(without_holiday), NOW)

    report = ics_sync.sync(feed(FEED.replace("SUMMARY:Urlaub\n", "SUMMARY:Urlaub verlängert\n")), NOW)

    assert report.updated == 1
    assert "Urlaub verlängert" in [item.title for item in _appointments()]


def test_an_event_the_user_archived_stays_hidden_even_after_the_sync_archived_it(feed):
    ics_sync.sync(feed(), NOW)
    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    ics_sync.sync(feed(without_holiday), NOW)
    holiday = next(i for i in _all_appointments() if i.title == "Urlaub")
    items_service.archive(holiday.id)

    ics_sync.sync(feed(), NOW)

    assert "Urlaub" not in [item.title for item in _appointments()]


def test_a_failing_calendar_logs_its_host_not_its_private_address(monkeypatch, caplog):
    """A subscribed calendar's address is a key: whoever has it can read the
    calendar. It stood in full in the log, token and all (2026-11-24)."""
    import logging

    import requests

    address = "https://outlook.example.com/owa/calendar/0123abcd@example.com/deadbeefcafe0123456789/calendar.ics"

    def refuse(url, **kwargs):
        raise requests.ConnectionError(
            "HTTPSConnectionPool(host='outlook.example.com', port=443): Max retries exceeded with url: "
            "/owa/calendar/0123abcd@example.com/deadbeefcafe0123456789/calendar.ics"
        )

    monkeypatch.setattr(ics_sync.requests, "get", refuse)
    caplog.set_level(logging.WARNING, logger="guppi.services.ics_sync")

    report = ics_sync.sync(address)

    assert "outlook.example.com" in caplog.text
    assert "deadbeefcafe0123456789" not in caplog.text
    assert "0123abcd@example.com" not in caplog.text
    assert "deadbeefcafe0123456789" not in report.error


def test_a_reencoded_address_is_taken_out_too():
    """Review of 2026-11-24: requests re-encodes the URL, so the stored query no
    longer matched ("x=a b" came back as "x=a%20b")."""
    text = ics_sync._redacted(
        "ConnectionError: Max retries exceeded with url: /p/tok%40en/c.ics?x=a%20b (Caused by X)",
        "https://h.example/p/tok@en/c.ics?x=a b",
    )

    assert "tok" not in text and "a%20b" not in text
    assert "Caused by X" in text


def test_a_short_source_does_not_shred_the_message():
    assert ics_sync._redacted("Exception x happened", "x") == "Exception x happened"
