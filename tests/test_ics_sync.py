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
from guppi.services import taxonomy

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


def _pull(source: str, now=None, category: str = "") -> ics_sync.Report:
    """One pull of `source` as the first subscription."""
    return ics_sync.sync(ics_sync.Subscription("1", source, category), now)


def _subscribe(*sources: str) -> None:
    ics_sync.save_subscriptions([{"url": source} for source in sources])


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
    report = _pull(feed(), NOW)

    assert report.ok
    assert report.created == 6  # 5 series occurrences + the all-day event
    titles = [item.title for item in _appointments()]
    # 27.10., 10., 17. and 24.11. carry the series title; 3.11. was moved in
    # the calendar and has its own.
    assert titles.count("Wochenmeeting") == 4
    assert "Wochenmeeting (verschoben)" in titles
    assert "Urlaub" in titles


def test_a_cancelled_event_is_not_imported(feed):
    _pull(feed(), NOW)

    assert "Kundentermin" not in [item.title for item in _appointments()]


def test_an_all_day_event_is_marked_and_not_stored_as_midnight(feed):
    _pull(feed(), NOW)

    holiday = next(item for item in _appointments() if item.title == "Urlaub")
    assert holiday.all_day is True
    assert holiday.due_at == datetime(2026, 11, 2, 0, 0)


def test_location_and_description_are_kept(feed):
    _pull(feed(), NOW)

    meeting = next(item for item in _appointments() if item.title == "Wochenmeeting")
    assert "Raum 3" in meeting.notes
    assert "Agenda im Wiki" in meeting.notes


def test_the_moved_occurrence_keeps_the_time_the_calendar_gave_it(feed):
    """A moved occurrence of a series is its own appointment, not the slot."""
    _pull(feed(), NOW)

    moved = next(item for item in _appointments() if item.title.startswith("Wochenmeeting (ver"))
    assert moved.due_at == datetime(2026, 11, 3, 14, 0)
    assert moved.end_at == datetime(2026, 11, 3, 15, 0)


# --- pulling twice ----------------------------------------------------------


def test_a_second_pull_creates_nothing_new(feed):
    source = feed()
    _pull(source, NOW)

    report = _pull(source, NOW)

    assert (report.created, report.updated, report.archived) == (0, 0, 0)
    assert len(_appointments()) == 6


def test_a_changed_event_is_updated_in_place(feed):
    source = feed()
    _pull(source, NOW)
    before = next(item for item in _appointments() if item.title == "Wochenmeeting")

    report = _pull(feed(FEED.replace("SUMMARY:Wochenmeeting\n", "SUMMARY:Wochenmeeting neu\n")), NOW)

    after = items_service.get(before.id)
    assert report.updated >= 1
    assert after.title == "Wochenmeeting neu"
    assert len(_appointments()) == 6  # ... and not one more


# --- what the user did here -------------------------------------------------


def test_a_deleted_import_is_not_brought_back(feed):
    """Deleting here means archiving; the next pull must respect that."""
    source = feed()
    _pull(source, NOW)
    meeting = next(item for item in _appointments() if item.title == "Wochenmeeting")
    items_service.archive(meeting.id)

    report = _pull(source, NOW)

    assert report.skipped >= 1
    assert items_service.get(meeting.id).archived_at is not None


def test_an_event_that_left_the_feed_leaves_the_week(feed):
    source = feed()
    _pull(source, NOW)
    assert len(_appointments()) == 6

    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    report = _pull(feed(without_holiday), NOW)

    assert report.archived == 1
    assert "Urlaub" not in [item.title for item in _appointments()]


def test_a_cancelled_occurrence_is_archived_too(feed):
    """Cancelling is how a calendar says "off", not how it stays silent."""
    source = feed()
    _pull(source, NOW)
    assert "Kundentermin" not in [item.title for item in _appointments()]
    # ... and when it was imported before the cancellation arrived:
    with_cancelled = FEED.replace("STATUS:CANCELLED\n", "")
    _pull(feed(with_cancelled), NOW)
    assert "Kundentermin" in [item.title for item in _appointments()]

    _pull(feed(), NOW)  # the feed again, now with STATUS:CANCELLED

    assert "Kundentermin" not in [item.title for item in _appointments()]


def test_nothing_outside_the_window_is_archived(feed):
    """A pull only looks at its window; what it never saw stays untouched."""
    old = items_service.create(
        ItemType.APPOINTMENT,
        "Weit in der Zukunft",
        due_at=NOW + timedelta(days=200),
    )
    items_service.update(old.id, external_source=ics_sync.SOURCE, external_id="1/alt@2027-05-17")

    report = _pull(feed(), NOW)

    assert report.archived == 0
    assert items_service.get(old.id).archived_at is None


# --- failures are reports, not exceptions ----------------------------------


def test_an_unreachable_subscription_reports_instead_of_raising(tmp_path):
    report = _pull(str(tmp_path / "gibtsnicht.ics"), NOW)

    assert not report.ok
    assert "FileNotFoundError" in report.error


def test_something_that_is_not_a_calendar_reports_instead_of_raising(feed):
    report = _pull(feed("das ist kein ical"), NOW)

    assert not report.ok


def test_an_event_without_a_uid_is_skipped_and_the_rest_arrives(feed):
    no_uid = FEED.replace("BEGIN:VEVENT\nUID:ganztag-1", "BEGIN:VEVENT\nUID:")

    report = _pull(feed(no_uid), NOW)

    assert report.ok
    assert report.skipped == 1
    assert "Urlaub" not in [item.title for item in _appointments()]
    assert "Wochenmeeting" in [item.title for item in _appointments()]


def test_a_feed_the_parser_cannot_read_reports_instead_of_raising(feed):
    """Half a calendar is worse than none: it is reported, not half imported."""
    without_start = FEED.replace(
        "DTSTART;TZID=Europe/Berlin:20261105T090000\nDTEND;TZID=Europe/Berlin:20261105T093000\n", ""
    )

    report = _pull(feed(without_start), NOW)

    assert not report.ok
    assert _appointments() == []  # nothing half-imported


# --- the trigger ------------------------------------------------------------


def test_nothing_is_due_without_a_subscription():
    assert ics_sync.is_due(NOW) is False


def test_the_first_pull_after_subscribing_is_due_at_once(feed):
    _subscribe(feed())

    assert ics_sync.is_due(NOW) is True


def test_a_pull_is_due_every_fifteen_minutes(feed):
    _subscribe(feed())
    settings.set("ics_last_sync", NOW.isoformat())

    assert ics_sync.is_due(NOW + timedelta(minutes=14)) is False
    assert ics_sync.is_due(NOW + timedelta(minutes=15)) is True


def test_a_failed_pull_still_waits_fifteen_minutes(feed, tmp_path):
    """A feed that is down must be retried in a quarter of an hour, not every
    minute for the rest of the afternoon."""
    _subscribe(str(tmp_path / "kaputt.ics"))

    report = ics_sync.sync_configured(NOW)

    assert not report.ok
    assert ics_sync.is_due(NOW + timedelta(minutes=1)) is False
    assert ics_sync.is_due(NOW + timedelta(minutes=15)) is True


def test_the_configured_pull_remembers_when_it_ran(feed):
    _subscribe(feed())

    ics_sync.sync_configured(NOW)

    assert settings.get("ics_last_sync") == NOW.isoformat()
    assert len(_appointments()) == 6


def test_an_event_the_sync_archived_comes_back_when_the_feed_has_it_again(feed):
    source = feed()
    _pull(source, NOW)
    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    _pull(feed(without_holiday), NOW)
    assert "Urlaub" not in [item.title for item in _appointments()]

    _pull(feed(), NOW)

    assert "Urlaub" in [item.title for item in _appointments()]


def test_a_restored_event_with_new_content_counts_once(feed):
    _pull(feed(), NOW)
    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    _pull(feed(without_holiday), NOW)

    report = _pull(feed(FEED.replace("SUMMARY:Urlaub\n", "SUMMARY:Urlaub verlängert\n")), NOW)

    assert report.updated == 1
    assert "Urlaub verlängert" in [item.title for item in _appointments()]


def test_an_event_the_user_archived_stays_hidden_even_after_the_sync_archived_it(feed):
    _pull(feed(), NOW)
    without_holiday = FEED.split("BEGIN:VEVENT\nUID:ganztag-1")[0] + "END:VCALENDAR\n"
    _pull(feed(without_holiday), NOW)
    holiday = next(i for i in _all_appointments() if i.title == "Urlaub")
    items_service.archive(holiday.id)

    _pull(feed(), NOW)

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

    report = _pull(address)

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


# --- the network that is not up yet (E127) ------------------------------------


def _sync_events() -> int:
    from guppi.db.models import ItemEvent

    with session() as s:
        return len(s.scalars(select(ItemEvent).where(ItemEvent.kind == "sync_ics")).all())


def test_a_first_offline_failure_is_quiet_and_retried_in_a_minute(feed, monkeypatch):
    """At login the app pulled 8–58 s before the network stood (27.–29.11.): that
    failure is no news, and a minute later the pull works."""
    import requests

    _subscribe("https://example.org/cal.ics")

    def offline(source):
        raise requests.ConnectionError("Name or service not known")

    monkeypatch.setattr(ics_sync, "_read", offline)

    report = ics_sync.sync_configured(NOW)

    assert not report.ok and report.quiet
    assert _sync_events() == 0
    assert ics_sync.is_due(NOW + timedelta(seconds=30)) is False
    assert ics_sync.is_due(NOW + timedelta(minutes=1)) is True


def test_a_network_late_by_minutes_stays_quiet(feed, monkeypatch):
    """08.12.: the app pulled at 13:22, the network stood at 13:24:08 — the retry a
    minute later still met no network and was reported (E186). Boot to network took
    up to 296 s on 15 boots, so the quiet retries go on for five minutes."""
    import requests

    _subscribe("https://example.org/cal.ics")
    monkeypatch.setattr(ics_sync, "_read", lambda source: (_ for _ in ()).throw(requests.Timeout("slow")))

    for minute in range(5):
        assert ics_sync.is_due(NOW + timedelta(minutes=minute)) is True
        assert ics_sync.sync_configured(NOW + timedelta(minutes=minute)).quiet

    assert _sync_events() == 0


def test_an_offline_failure_past_the_grace_is_reported_and_waits_the_interval(feed, monkeypatch):
    import requests

    _subscribe("https://example.org/cal.ics")
    monkeypatch.setattr(ics_sync, "_read", lambda source: (_ for _ in ()).throw(requests.Timeout("slow")))

    ics_sync.sync_configured(NOW)
    late = ics_sync.sync_configured(NOW + timedelta(minutes=5))

    assert not late.quiet
    assert _sync_events() == 1
    assert ics_sync.is_due(NOW + timedelta(minutes=6)) is False
    assert ics_sync.is_due(NOW + timedelta(minutes=20)) is True
    assert not ics_sync.sync_configured(NOW + timedelta(minutes=20)).quiet  # still down: still news


def test_a_run_left_over_from_yesterday_does_not_make_this_morning_loud(feed, monkeypatch):
    """The app stopped while offline: its run's start stays in the settings."""
    import requests

    _subscribe("https://example.org/cal.ics")
    monkeypatch.setattr(ics_sync, "_read", lambda source: (_ for _ in ()).throw(requests.Timeout("slow")))
    ics_sync.sync_configured(NOW - timedelta(hours=14))
    assert not ics_sync.sync_configured(NOW - timedelta(hours=13, minutes=50)).quiet

    assert ics_sync.sync_configured(NOW).quiet


def test_a_success_after_a_quiet_failure_starts_over(feed, monkeypatch):
    import requests

    url = feed()
    _subscribe(url)
    real_read = ics_sync._read
    monkeypatch.setattr(ics_sync, "_read", lambda source: (_ for _ in ()).throw(requests.ConnectionError("down")))
    ics_sync.sync_configured(NOW)
    monkeypatch.setattr(ics_sync, "_read", real_read)
    assert ics_sync.sync_configured(NOW + timedelta(minutes=1)).ok

    monkeypatch.setattr(ics_sync, "_read", lambda source: (_ for _ in ()).throw(requests.ConnectionError("down")))
    assert ics_sync.sync_configured(NOW + timedelta(minutes=20)).quiet  # a new first failure


def test_a_missing_file_is_no_network_question(feed, tmp_path):
    _subscribe(str(tmp_path / "kaputt.ics"))

    assert not ics_sync.sync_configured(NOW).quiet


def test_a_certificate_error_is_no_late_network(feed, monkeypatch):
    """requests counts SSLError as a ConnectionError, but a minute cures no certificate."""
    import requests

    _subscribe("https://example.org/cal.ics")
    monkeypatch.setattr(ics_sync, "_read", lambda source: (_ for _ in ()).throw(requests.exceptions.SSLError("bad cert")))

    assert not ics_sync.sync_configured(NOW).quiet


# --- a category for the subscribed calendar ---------------------------------
# The user, 2026-12-02: "outlook-termine bekommen kategorie arbeit" — 224 mirrors had none,
# so filters and statistics did not count them anywhere.


def test_a_subscribed_calendar_files_its_appointments_under_its_category(feed):
    _pull(feed(), NOW, category="Arbeit")

    assert {item.category for item in _appointments()} == {"Arbeit"}


def test_mirrors_pulled_before_the_setting_get_it_on_the_next_pull(feed):
    source = feed()
    _pull(source, NOW)
    assert {item.category for item in _appointments()} == {None}

    _pull(source, NOW, category="Arbeit")

    assert {item.category for item in _appointments()} == {"Arbeit"}


def test_a_category_the_user_gave_one_mirror_is_kept(feed):
    source = feed()
    _pull(source, NOW, category="Arbeit")
    first = _appointments()[0]
    items_service.update(first.id, category="Arzt")

    _pull(source, NOW, category="Arbeit")

    assert items_service.get(first.id).category == "Arzt"


def test_a_category_no_longer_in_the_list_files_nothing(feed):
    _pull(feed(), NOW, category="Stadtwerke")  # not an appointment category

    assert {item.category for item in _appointments()} == {None}


def test_mirrors_outside_the_pulled_window_are_filed_too(feed):
    """Seen live: 63 past mirrors (22.10.–25.11.) were no longer in the feed and kept no category."""
    old = items_service.create(ItemType.APPOINTMENT, "Vor zwei Monaten", due_at=NOW - timedelta(days=60))
    items_service.update(old.id, external_source=ics_sync.SOURCE, external_id="1/alt@2026-08-21")

    _pull(feed(), NOW, category="Arbeit")

    assert items_service.get(old.id).category == "Arbeit"


# --- several subscriptions ---------------------------------------------------
# The user, 2026-12-09: "nur einen kalender abonnieren, da sollen aber unbegrenzt viele möglich sein".

OTHER = (
    FEED.replace("UID:serie-1", "UID:serie-2")
    .replace("Wochenmeeting", "Teamrunde")
    .replace("UID:ganztag-1", "UID:ganztag-2")
    .replace("SUMMARY:Urlaub", "SUMMARY:Messe")
)


@pytest.fixture
def two_feeds(tmp_path):
    work, home = tmp_path / "work.ics", tmp_path / "home.ics"
    work.write_text(FEED, encoding="utf-8")
    home.write_text(OTHER, encoding="utf-8")
    return str(work), str(home)


def _first_words() -> set[str]:
    return {item.title.split(" ")[0] for item in _appointments()}


def test_every_subscription_is_pulled_under_its_own_category(two_feeds):
    work, home = two_feeds
    ics_sync.save_subscriptions([{"url": work, "category": "Arbeit"}, {"url": home, "category": "Freizeit"}])

    report = ics_sync.sync_configured(NOW)

    assert report.ok and report.created == 12
    by_category: dict = {}
    for item in _appointments():
        by_category.setdefault(item.category, set()).add(item.title.split(" ")[0])
    assert by_category == {"Arbeit": {"Wochenmeeting", "Urlaub"}, "Freizeit": {"Teamrunde", "Messe"}}


def test_one_calendar_does_not_archive_what_another_one_holds(two_feeds):
    """Each pull reconciles only its own appointments: what the second feed lacks is the first one's business."""
    work, home = two_feeds
    _subscribe(work, home)
    ics_sync.sync_configured(NOW)

    report = ics_sync.sync_configured(NOW + timedelta(minutes=15))

    assert report.archived == 0 and report.created == 0
    assert len(_appointments()) == 12


def test_the_same_calendar_twice_is_two_subscriptions(feed):
    """The same UID in two feeds (a shared meeting) is two appointments, not a clash of the unique index."""
    source = feed()
    _subscribe(source, source)

    report = ics_sync.sync_configured(NOW)

    assert report.ok and len(_appointments()) == 12


def test_a_new_subscription_gets_a_fresh_id_and_the_others_keep_theirs(two_feeds):
    work, home = two_feeds
    _subscribe(work)
    first = ics_sync.subscriptions()[0]

    ics_sync.save_subscriptions([{"id": first.id, "url": work}, {"url": home}])

    ids = [subscription.id for subscription in ics_sync.subscriptions()]
    assert ids[0] == first.id and ids[1] != first.id and len(set(ids)) == 2


def test_an_id_once_given_is_not_given_again(two_feeds):
    """A removed calendar's archived appointments keep their id; a new subscription must not adopt them."""
    work, home = two_feeds
    _subscribe(work, home)
    ics_sync.sync_configured(NOW)
    second = ics_sync.subscriptions()[1]
    ics_sync.save_subscriptions([{"id": ics_sync.subscriptions()[0].id, "url": work}])

    ics_sync.save_subscriptions([{"id": ics_sync.subscriptions()[0].id, "url": work}, {"url": home}])

    assert ics_sync.subscriptions()[1].id != second.id


def test_a_removed_subscription_takes_its_appointments_along(two_feeds):
    work, home = two_feeds
    _subscribe(work, home)
    ics_sync.sync_configured(NOW)
    keep = ics_sync.subscriptions()[0]

    ics_sync.save_subscriptions([{"id": keep.id, "url": work}], now=NOW)

    assert _first_words() == {"Wochenmeeting", "Urlaub"}


def test_a_row_without_an_address_is_dropped_and_a_foreign_category_refused(feed):
    ics_sync.save_subscriptions([{"url": "  "}, {"url": feed()}])
    assert len(ics_sync.subscriptions()) == 1

    with pytest.raises(ValueError):
        ics_sync.save_subscriptions([{"url": feed(), "category": "Stadtwerke"}])


def test_one_broken_calendar_does_not_stop_the_others(two_feeds, tmp_path):
    work, _home = two_feeds
    _subscribe(str(tmp_path / "kaputt.ics"), work)

    report = ics_sync.sync_configured(NOW)

    assert not report.ok and "kaputt.ics" in report.error
    assert len(_appointments()) == 6


def test_the_settings_page_lists_the_subscriptions_and_saves_the_list(feed):
    import json

    from guppi.web import settings_schema

    settings_schema.save("ics_subscriptions", json.dumps([{"url": feed(), "category": "Arbeit"}]))

    fields = [field for group in settings_schema.build()["groups"] for field in group["fields"]]
    field = next(field for field in fields if field.get("key") == "ics_subscriptions")
    assert [row["category"] for row in field["value"]] == ["Arbeit"]
    assert [option["value"] for option in field["options"]][1:] == taxonomy.categories(taxonomy.APPOINTMENT)
    with pytest.raises(ValueError):
        settings_schema.save("ics_subscriptions", "kein json")


def test_a_pull_that_was_running_when_its_calendar_was_removed_brings_nothing_back(two_feeds, monkeypatch):
    """The pull started with both calendars; the user removed the second while the first was read. Its appointments
    were archived by that — the running pull must neither restore them nor add new ones."""
    work, home = two_feeds
    _subscribe(work, home)
    ics_sync.sync_configured(NOW)
    keep = ics_sync.subscriptions()[0]
    real_read = ics_sync._read

    def read_and_remove_meanwhile(source):
        if source == home:
            ics_sync.save_subscriptions([{"id": keep.id, "url": work}], now=NOW)
        return real_read(source)

    monkeypatch.setattr(ics_sync, "_read", read_and_remove_meanwhile)

    ics_sync.sync_configured(NOW + timedelta(minutes=15))

    assert _first_words() == {"Wochenmeeting", "Urlaub"}
