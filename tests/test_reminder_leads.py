"""Several reminder times per entry, configurable in minutes-before.

The rules: every configured lead fires once, several passed thresholds
collapse into a single notification (an app closed all afternoon must not fire
three banners for the same appointment), and a typo in the settings field can
never switch reminders off.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.models import ItemType, PlanKind
from guppi.i18n import t
from guppi.services import items as items_service
from guppi.services import planner, reminders
from guppi.services import settings as settings_service

DUE = datetime(2026, 7, 29, 14, 0)


def _appointment(**fields):
    return items_service.create(type=ItemType.APPOINTMENT, title="Kickoff", due_at=DUE, **fields)


# --- the setting -----------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("60, 15, 0", [60, 15, 0]),
        ("15", [15]),
        ("0", [0]),
        ("15;60", [60, 15]),  # semicolons happen
        ("15, 15, 60", [60, 15]),  # a duplicate is one reminder
        ("60, abc, -5, 99999", [60]),  # nonsense dropped, not refused
        ("", [15, 0]),  # empty falls back to the default
        ("nur quatsch", [15, 0]),
    ],
)
def test_the_setting_is_read_forgivingly(raw, expected):
    assert reminders.parse_leads(raw) == expected


def test_the_configured_leads_are_used():
    settings_service.set("reminder_leads", "90, 10")
    assert reminders.leads() == [90, 10]


# --- firing ----------------------------------------------------------------


def test_every_configured_lead_fires_once():
    settings_service.set("reminder_leads", "60, 15, 0")
    item = _appointment()

    fired = []
    for minutes_before in (75, 60, 30, 15, 5, 0):
        now = DUE - timedelta(minutes=minutes_before)
        due = reminders.due_with_leads(now)
        if due:
            fired.append((minutes_before, due[0][1]))
            reminders.mark_reminded([item.id], now)

    # Announced at each threshold, with the lead that triggered it.
    assert fired == [(60, 60), (15, 15), (0, 0)]


def test_a_backlog_collapses_into_one_notification():
    """Closed all afternoon: three thresholds passed, one banner."""
    settings_service.set("reminder_leads", "60, 15, 0")
    item = _appointment()

    due = reminders.due_with_leads(DUE + timedelta(minutes=5))

    assert [lead for _item, lead in due] == [0]  # the newest one, not all three
    reminders.mark_reminded([item.id], DUE + timedelta(minutes=5))
    assert reminders.due_with_leads(DUE + timedelta(minutes=10)) == []


def test_nothing_fires_before_the_earliest_lead():
    settings_service.set("reminder_leads", "60, 15")
    _appointment()

    assert reminders.due_with_leads(DUE - timedelta(minutes=61)) == []


def test_tasks_are_reminded_on_the_same_schedule():
    settings_service.set("reminder_leads", "30")
    items_service.create(type=ItemType.TASK, title="Angebot", due_at=DUE)

    assert reminders.due_for_reminder(DUE - timedelta(minutes=29))
    assert not reminders.due_for_reminder(DUE - timedelta(minutes=31))


def test_a_plan_task_is_reminded_when_its_period_starts():
    settings_service.set("reminder_leads", "15, 0")
    plan = planner.create_plan("Tag", PlanKind.DAY, DUE, DUE + timedelta(hours=3))
    task = items_service.create(type=ItemType.TASK, title="Packen")
    planner.attach(plan.id, task.id)
    planner.update_item(task.id, start_at=DUE, due_at=DUE + timedelta(hours=2))

    assert reminders.due_for_start(DUE - timedelta(minutes=1)) == []
    assert [item.id for item in reminders.due_for_start(DUE)] == [task.id]

    reminders.mark_reminded([task.id], DUE)
    assert reminders.due_for_start(DUE + timedelta(minutes=1)) == []
    assert reminders.due_for_start(DUE + timedelta(hours=2)) == []  # after the end


def test_a_done_or_snoozed_entry_is_left_alone():
    settings_service.set("reminder_leads", "15, 0")
    done = _appointment()
    items_service.set_done(done.id, True)
    snoozed = items_service.create(type=ItemType.APPOINTMENT, title="Verschoben", due_at=DUE)
    items_service.update(snoozed.id, snoozed_until=DUE + timedelta(hours=2))

    assert reminders.due_with_leads(DUE) == []


# --- what the notification says --------------------------------------------


def test_a_plan_task_names_the_start_and_end_of_its_period():
    plan = planner.create_plan("Tag", PlanKind.DAY, DUE, DUE + timedelta(hours=3))
    task = items_service.create(type=ItemType.TASK, title="Packen")
    planner.attach(plan.id, task.id)
    planner.update_item(task.id, start_at=DUE, due_at=DUE + timedelta(hours=2))

    title, body = reminders.message_for(items_service.get(task.id), at_start=True)
    assert title == t("reminder.task.start.title") and body == "Packen"

    title, body = reminders.message_for(items_service.get(task.id))
    assert title == t("reminder.task.end.title") and body == "Packen"


def test_an_early_reminder_says_how_early_it_is():
    item = _appointment()

    _title, body = reminders.message_for(item, lead=60)
    assert reminders.lead_label(60) in body
    assert "14:00" in body

    _title, at_time = reminders.message_for(item, lead=0)
    assert at_time.startswith("14:00")  # no prefix at the time itself


@pytest.mark.parametrize("minutes, part", [(15, "15"), (60, "1"), (90, "1")])
def test_the_lead_is_labelled_in_hours_and_minutes(minutes, part):
    assert part in reminders.lead_label(minutes)


# --- the notice in the app -------------------------------------------------


@pytest.mark.parametrize(
    ("lang", "count", "text"),
    [("de", 1, "1 Erinnerung"), ("de", 3, "3 Erinnerungen"), ("en", 1, "1 reminder"), ("en", 2, "2 reminders")],
)
def test_fired_notice_is_translated_with_singular_and_plural(lang, count, text):
    from guppi import i18n

    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        assert reminders.fired_notice(count) == text
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize(
    ("titles", "text"),
    [
        (["Mittagessen mit Lisa"], "Erinnerung: Mittagessen mit Lisa"),
        (["A", "B"], "2 Erinnerungen: A, B"),
        (["A", "B", "C", "D"], "4 Erinnerungen: A, B, C …"),
    ],
)
def test_the_notice_says_what_it_reminded_of(titles, text):
    """Lived in (E64): "1 Erinnerung" — of what? The banner is easy to miss (the
    code says so itself), and the notice vanished on a click without telling."""
    from guppi import i18n

    previous = i18n.get_language()
    i18n.set_language("de")
    try:
        assert reminders.fired_notice(titles) == text
    finally:
        i18n.set_language(previous)


def test_fire_due_names_what_went_out(monkeypatch):
    import asyncio

    sent = []

    async def fake_notify(title, body):
        sent.append(title)
        return True

    monkeypatch.setattr(reminders, "notify", fake_notify)
    now = datetime(2026, 11, 24, 11, 50)
    items_service.create(ItemType.APPOINTMENT, "Mittagessen mit Lisa", due_at=datetime(2026, 11, 24, 12, 0))

    fired = asyncio.run(reminders.fire_due(now))

    assert "Mittagessen mit Lisa" in fired
