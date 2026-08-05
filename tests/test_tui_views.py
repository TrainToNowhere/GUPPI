"""Behaviour tests for the ported TUI views.

The outbox worker is off everywhere (run_worker_loop=False) so nothing here
reaches Ollama; the AI-driven views are tested through their state, not through
a live model.
"""

import asyncio
import threading
from datetime import datetime, timedelta

import pytest

from textual.widgets import Button, Static, TextArea

from mindunload.db.engine import session
from mindunload.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    ItemType,
    Priority,
)
from mindunload.services import capture as capture_service
from mindunload.services import items as items_service
from mindunload.tui.app import MindUnloadApp
from mindunload.tui.screens.item_dialog import NO_VALUE, ItemDialog
from mindunload.tui.views.appointments import AppointmentsView, DayRow
from mindunload.tui.views.chat import ChatView
from mindunload.tui.views.items_list import ItemsListView

pytest.importorskip("textual")


def app() -> MindUnloadApp:
    return MindUnloadApp(run_worker_loop=False)


async def goto(pilot, widget_id: str):
    """Select a view by its widget id and give it focus, as Enter on the sidebar does."""
    index = [wid for _key, wid in pilot.app.nav].index(widget_id)
    pilot.app.query_one("#nav").index = pilot.app.row_of(index)
    await pilot.pause()
    pilot.app._enter_view(index)
    await pilot.pause()
    return pilot.app.query_one(f"#{widget_id}")


# --- item list ------------------------------------------------------------


@pytest.mark.asyncio
async def test_task_list_toggles_done_and_archives():
    task = items_service.create(type=ItemType.TASK, title="Angebot schreiben")
    async with app().run_test() as pilot:
        view = await goto(pilot, "tasks")
        assert isinstance(view, ItemsListView)
        assert view.list_view.index == 0

        await pilot.press("space")
        assert items_service.get(task.id).done is True
        # Ticked off, it leaves "Offen" — and is waiting under "Erledigt".
        assert not view.list_view.children
        view.filter = "done"
        await view.refresh_view()
        assert len(view.list_view.children) == 1

        await pilot.press("space")
        assert items_service.get(task.id).done is False

        view.filter = "all"
        await view.refresh_view()
        await pilot.press("a")
        assert items_service.list_active(ItemType.TASK) == []
        assert not view.query_one("#tasks-empty").has_class("hidden")


@pytest.mark.asyncio
async def test_every_filter_carries_its_own_count():
    from textual.widgets import Button

    items_service.create(type=ItemType.TASK, title="Offen")
    done = items_service.create(type=ItemType.TASK, title="Fertig")
    items_service.set_done(done.id, True)

    async with app().run_test() as pilot:
        view = await goto(pilot, "tasks")
        await view.refresh_view()
        labels = {
            key: str(view.query_one(f"#tasks-filter-{key}", Button).label)
            for key in ("open", "today", "done", "all")
        }
        assert "(1)" in labels["open"]
        assert "(1)" in labels["done"]
        assert "(2)" in labels["all"]


@pytest.mark.asyncio
async def test_done_entries_stay_in_the_tab_and_sink_to_the_bottom():
    """The 24 h Ausblendregel answers "what still needs attention"; it must not
    decide how long a finished entry may be looked back at (keep_done)."""
    old = items_service.create(type=ItemType.TASK, title="Vorgestern erledigt")
    items_service.update(old.id, done=True, done_at=datetime.now() - timedelta(days=2))
    items_service.create(type=ItemType.TASK, title="Noch offen")

    async with app().run_test() as pilot:
        view = await goto(pilot, "tasks")
        view.filter = "all"
        await view.refresh_view()
        rendered = [str(row.query_one("Static").render()) for row in view.list_view.children]
        assert len(rendered) == 2
        assert "Noch offen" in rendered[0]
        assert "Vorgestern erledigt" in rendered[1]


@pytest.mark.asyncio
async def test_the_header_search_filters_the_active_list():
    items_service.create(type=ItemType.TASK, title="Steuer machen")
    items_service.create(type=ItemType.TASK, title="Angebot schreiben")

    async with app().run_test() as pilot:
        view = await goto(pilot, "tasks")
        search = pilot.app.query_one("#search")
        assert not search.disabled
        search.value = "steuer"
        await pilot.pause()
        rendered = [str(row.query_one("Static").render()) for row in view.list_view.children]
        assert len(rendered) == 1
        assert "Steuer machen" in rendered[0]

        # Switching views drops the query with the view it was typed for.
        await goto(pilot, "ideas")
        assert search.value == ""


@pytest.mark.asyncio
async def test_search_is_disabled_where_nothing_is_filtered():
    async with app().run_test() as pilot:
        await goto(pilot, "settings-view")
        assert pilot.app.query_one("#search").disabled


@pytest.mark.asyncio
async def test_an_idea_becomes_a_task_in_place():
    idea = items_service.create(type=ItemType.IDEA, title="Terminal selbst bauen")
    async with app().run_test() as pilot:
        await goto(pilot, "ideas")
        await pilot.press("c")
        updated = items_service.get(idea.id)
        assert updated.type is ItemType.TASK
        assert updated.id == idea.id  # in place: the entry keeps its history


@pytest.mark.asyncio
async def test_task_list_shows_priority_and_due():
    items_service.create(
        type=ItemType.TASK,
        title="Steuer",
        priority=Priority.HIGH,
        due_at=datetime.now() + timedelta(days=1),
        category="Privat",
        tags=["finanzen"],
    )
    async with app().run_test() as pilot:
        view = await goto(pilot, "tasks")
        rendered = str(view.list_view.children[0].query_one("Static").render())
        assert "Steuer" in rendered
        assert "Privat" in rendered
        assert "#finanzen" in rendered


@pytest.mark.asyncio
async def test_an_idea_is_ticked_off_like_everything_else():
    """Ideas used to be the one list where the status box did nothing."""
    items_service.create(type=ItemType.IDEA, title="Terminal selbst bauen")
    async with app().run_test() as pilot:
        await goto(pilot, "ideas")
        await pilot.press("space")
        assert items_service.list_active(ItemType.IDEA)[0].done is True


@pytest.mark.asyncio
async def test_only_the_matching_type_is_listed():
    items_service.create(type=ItemType.TASK, title="Eine Aufgabe")
    items_service.create(type=ItemType.IDEA, title="Eine Idee")
    async with app().run_test() as pilot:
        ideas = await goto(pilot, "ideas")
        titles = [str(row.query_one("Static").render()) for row in ideas.list_view.children]
        assert len(titles) == 1
        assert "Eine Idee" in titles[0]


# --- item dialog ----------------------------------------------------------


@pytest.mark.asyncio
async def test_dialog_creates_an_item_with_a_typed_due_date():
    async with app().run_test() as pilot:
        await goto(pilot, "tasks")
        await pilot.press("n")
        dialog = pilot.app.screen
        assert isinstance(dialog, ItemDialog)

        dialog.query_one("#title").value = "Zahnarzt anrufen"
        dialog.query_one("#due").value = "morgen 09:30"
        dialog.query_one("#category").value = "Privat"
        dialog.query_one("#tags").value = "gesundheit, telefon"
        dialog.action_save()
        await pilot.pause()

        item = items_service.list_active(ItemType.TASK)[0]
        assert item.title == "Zahnarzt anrufen"
        assert item.due_at == (datetime.now() + timedelta(days=1)).replace(
            hour=9, minute=30, second=0, microsecond=0
        )
        assert item.category == "Privat"
        assert item.tags == ["gesundheit", "telefon"]


@pytest.mark.asyncio
async def test_dialog_refuses_an_empty_title():
    async with app().run_test() as pilot:
        await goto(pilot, "tasks")
        await pilot.press("n")
        dialog = pilot.app.screen
        dialog.query_one("#title").value = "   "
        dialog.action_save()
        await pilot.pause()

        assert isinstance(pilot.app.screen, ItemDialog)  # still open
        assert not dialog.query_one("#dialog-error").has_class("hidden")
        assert items_service.list_active(ItemType.TASK) == []


@pytest.mark.asyncio
async def test_dialog_refuses_recurrence_without_a_due_date():
    async with app().run_test() as pilot:
        await goto(pilot, "tasks")
        await pilot.press("n")
        dialog = pilot.app.screen
        dialog.query_one("#title").value = "Wochenbericht"
        dialog.query_one("#recurrence").value = "weekly:1"
        dialog.action_save()
        await pilot.pause()

        assert isinstance(pilot.app.screen, ItemDialog)
        assert items_service.list_active(ItemType.TASK) == []


@pytest.mark.asyncio
async def test_dialog_reports_an_unparseable_date():
    async with app().run_test() as pilot:
        await goto(pilot, "tasks")
        await pilot.press("n")
        dialog = pilot.app.screen
        dialog.query_one("#title").value = "Irgendwas"
        dialog.query_one("#due").value = "irgendwann"
        dialog.action_save()
        await pilot.pause()

        assert isinstance(pilot.app.screen, ItemDialog)
        assert items_service.list_active(ItemType.TASK) == []


@pytest.mark.asyncio
async def test_editing_keeps_the_type_and_updates_fields():
    item = items_service.create(type=ItemType.IDEA, title="Alte Idee")
    async with app().run_test() as pilot:
        view = await goto(pilot, "ideas")
        view.action_edit()
        await pilot.pause()
        dialog = pilot.app.screen

        assert dialog.query_one("#type").disabled  # type is fixed once created
        dialog.query_one("#title").value = "Bessere Idee"
        dialog.query_one("#priority").value = Priority.HIGH.value
        dialog.action_save()
        await pilot.pause()

        updated = items_service.get(item.id)
        assert updated.title == "Bessere Idee"
        assert updated.priority == Priority.HIGH
        assert updated.type == ItemType.IDEA


@pytest.mark.asyncio
async def test_cancelling_the_dialog_changes_nothing():
    async with app().run_test() as pilot:
        await goto(pilot, "tasks")
        await pilot.press("n")
        pilot.app.screen.query_one("#title").value = "Nicht speichern"
        await pilot.press("escape")
        await pilot.pause()

        assert not isinstance(pilot.app.screen, ItemDialog)
        assert items_service.list_active(ItemType.TASK) == []


@pytest.mark.asyncio
async def test_priority_and_recurrence_default_to_none():
    async with app().run_test() as pilot:
        await goto(pilot, "tasks")
        await pilot.press("n")
        dialog = pilot.app.screen
        assert dialog.query_one("#priority").value == NO_VALUE
        assert dialog.query_one("#recurrence").value == NO_VALUE
        dialog.query_one("#title").value = "Ohne alles"
        dialog.action_save()
        await pilot.pause()

        item = items_service.list_active(ItemType.TASK)[0]
        assert item.priority is None
        assert item.recurrence is None


# --- meeting draft in the chat --------------------------------------------


@pytest.mark.asyncio
async def test_a_meeting_draft_is_editable_and_accepted_into_the_wiki():
    """The recording's bubble names the file; the answer is a draft, not an entry."""
    capture = capture_service.enqueue(
        "also guten morgen ähm das budget bleibt bei 40k",
        CaptureMode.MEETING,
        audio_path="/tmp/meeting-test.wav",
        audio_seconds=95,
    )
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.DONE
        s.add(
            ChatMessage(
                capture_id=capture.id,
                summary_json={"meeting": {"title": "Sprint-Planung", "text": "## Budget\n40k."}},
            )
        )
    with session() as s:
        message_id = s.query(ChatMessage).one().id

    async with app().run_test() as pilot:
        view = await goto(pilot, "chat")
        assert isinstance(view, ChatView)
        view.query_one("#mode").value = CaptureMode.MEETING.value  # its mode, its transcript
        await pilot.pause()
        rendered = " ".join(str(w.render()) for w in view.query(Static))
        assert "1:35" in rendered  # the recording's length, as a voice note shows it

        text = view.query_one(f"#draft-text-{message_id}", TextArea)
        text.text = "## Budget\n40k, korrigiert."
        await pilot.pause()
        view.query_one(f"#accept-{message_id}", Button).press()
        await pilot.pause()
        await pilot.pause()

    notes = items_service.list_active(ItemType.NOTE)
    assert [n.title for n in notes] == ["Sprint-Planung"]
    assert "korrigiert" in notes[0].notes


@pytest.mark.asyncio
async def test_an_edited_draft_survives_a_rebuild_of_the_transcript():
    capture = capture_service.enqueue("transkript", CaptureMode.MEETING)
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.DONE
        s.add(
            ChatMessage(
                capture_id=capture.id,
                summary_json={"meeting": {"title": "Meeting", "text": "roh"}},
            )
        )
    with session() as s:
        message_id = s.query(ChatMessage).one().id

    async with app().run_test() as pilot:
        view = await goto(pilot, "chat")
        view.query_one("#mode").value = CaptureMode.MEETING.value
        await pilot.pause()
        view.query_one(f"#draft-text-{message_id}", TextArea).text = "halb getippt"
        await pilot.pause()

        await view.refresh_view()  # what the outbox worker triggers on every result
        await pilot.pause()

        assert view.query_one(f"#draft-text-{message_id}", TextArea).text == "halb getippt"


# --- global new-item shortcut ---------------------------------------------


@pytest.mark.asyncio
async def test_ctrl_n_picks_the_type_from_the_active_view():
    async with app().run_test() as pilot:
        await goto(pilot, "goals")
        await pilot.press("ctrl+n")
        assert pilot.app.screen.query_one("#type").value == ItemType.GOAL.value
        await pilot.press("escape")

        await goto(pilot, "appointments-view")
        await pilot.press("ctrl+n")
        assert pilot.app.screen.query_one("#type").value == ItemType.APPOINTMENT.value


# --- appointments ---------------------------------------------------------


@pytest.mark.asyncio
async def test_appointment_week_shows_free_days_and_entries():
    when = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    items_service.create(type=ItemType.APPOINTMENT, title="Zahnarzt", due_at=when)
    async with app().run_test() as pilot:
        view = await goto(pilot, "appointments-view")
        assert isinstance(view, AppointmentsView)
        rows = list(view.query_one("#weeks").children)

        booked = [r for r in rows if isinstance(r, DayRow) and r.item_id is not None]
        free = [r for r in rows if isinstance(r, DayRow) and r.item_id is None]
        assert len(booked) == 1
        assert booked[0].day == when.date()
        assert "Zahnarzt" in str(booked[0].query_one("Static").render())
        assert free, "free days must stay visible (plan §2)"
        # One week at a time, exactly as the GUI's grid shows one.
        assert len({r.day for r in rows if isinstance(r, DayRow)}) == 7


@pytest.mark.asyncio
async def test_an_appointment_can_be_deleted_from_the_week():
    when = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    items_service.create(type=ItemType.APPOINTMENT, title="Zahnarzt", due_at=when)
    async with app().run_test() as pilot:
        view = await goto(pilot, "appointments-view")
        rows = list(view.query_one("#weeks").children)
        booked = next(i for i, r in enumerate(rows) if isinstance(r, DayRow) and r.item_id is not None)
        view.query_one("#weeks").index = booked
        await pilot.pause()

        await view.action_archive()
        assert items_service.list_active(ItemType.APPOINTMENT) == []
        assert not [
            r for r in view.query_one("#weeks").children if isinstance(r, DayRow) and r.item_id is not None
        ]

        # A free day has nothing to delete — the key must not act on the day.
        free = next(i for i, r in enumerate(view.query_one("#weeks").children) if isinstance(r, DayRow))
        view.query_one("#weeks").index = free
        await view.action_archive()
        await pilot.pause()


@pytest.mark.asyncio
async def test_the_week_can_be_stepped_and_brought_back():
    """The GUI's chevrons and "Diese Woche", as keys."""
    when = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(weeks=1)
    items_service.create(type=ItemType.APPOINTMENT, title="Nächste Woche", due_at=when)
    async with app().run_test() as pilot:
        view = await goto(pilot, "appointments-view")
        assert not any(
            r.item_id for r in view.query_one("#weeks").children if isinstance(r, DayRow)
        )

        this_monday = view.monday
        await view.action_next_week()
        assert view.monday == this_monday + timedelta(weeks=1)
        booked = [r for r in view.query_one("#weeks").children if isinstance(r, DayRow) and r.item_id]
        assert len(booked) == 1
        assert "Nächste Woche" in str(booked[0].query_one("Static").render())

        await view.action_this_week()
        assert view.monday == this_monday


@pytest.mark.asyncio
async def test_enter_on_a_free_day_prefills_that_date():
    async with app().run_test() as pilot:
        view = await goto(pilot, "appointments-view")
        weeks = view.query_one("#weeks")
        row = next(r for r in weeks.children if isinstance(r, DayRow))
        weeks.index = list(weeks.children).index(row)
        view.action_open()
        await pilot.pause()

        assert pilot.app.screen.query_one("#type").value == ItemType.APPOINTMENT.value
        assert pilot.app.screen.query_one("#due").value.startswith(row.day.strftime("%d.%m.%Y"))


# --- settings -------------------------------------------------------------


@pytest.mark.asyncio
async def test_settings_save_writes_values_back():
    from mindunload.services import settings as settings_service

    async with app().run_test() as pilot:
        view = await goto(pilot, "settings-view")
        view.query_one("#ollama_base_url").value = "http://otherhost:11434"
        view.query_one("#briefing_time").value = "07:15"
        view.query_one("#language").value = "en"
        # Several reminder times, written as they come to mind — stored sorted
        # and cleaned up, so the field shows what the reminders really do.
        view.query_one("#reminder_leads").value = "15, 60, quatsch"
        view.action_save()
        await pilot.pause()

        assert settings_service.get("ollama_base_url") == "http://otherhost:11434"
        assert settings_service.get("briefing_time") == "07:15"
        assert settings_service.get("language") == "en"
        assert settings_service.get("reminder_leads") == "60, 15"


@pytest.mark.asyncio
async def test_settings_save_writes_the_recording_devices(monkeypatch):
    """A meeting records the mic plus a monitor input — both are picked here."""
    from mindunload.services import settings as settings_service
    from mindunload.services import voice

    monkeypatch.setattr(
        voice, "list_input_devices", lambda: ["HD Webcam Mic", "Monitor of Speakers"]
    )
    async with app().run_test() as pilot:
        view = await goto(pilot, "settings-view")
        view.query_one("#audio_input_device").value = "HD Webcam Mic"
        view.query_one("#system_audio_device").value = "Monitor of Speakers"
        view.action_save()
        await pilot.pause()

        assert settings_service.get("audio_input_device") == "HD Webcam Mic"
        assert settings_service.get("system_audio_device") == "Monitor of Speakers"


@pytest.mark.asyncio
async def test_settings_sound_switches_are_mutually_exclusive():
    from textual.widgets import Switch

    from mindunload.services import announce

    async with app().run_test() as pilot:
        view = await goto(pilot, "settings-view")
        speech = view.query_one("#sound-speech", Switch)
        chime = view.query_one("#sound-chime", Switch)

        speech.value = True
        await pilot.pause()
        assert chime.value is False

        chime.value = True
        await pilot.pause()
        assert speech.value is False  # the other one went off with it

        view.action_save()
        await pilot.pause()
        assert announce.mode() == announce.CHIME


@pytest.mark.asyncio
async def test_settings_export_and_import_round_trip(tmp_path):
    items_service.create(type=ItemType.TASK, title="Exportier mich")
    target = tmp_path / "export.json"

    async with app().run_test() as pilot:
        view = await goto(pilot, "settings-view")
        view.query_one("#transfer-path").value = str(target)
        view._export()
        await pilot.pause()
        assert target.exists()

        items_service.archive(items_service.list_active(ItemType.TASK)[0].id)
        assert items_service.list_active(ItemType.TASK) == []

        view._import()
        await pilot.pause()
        assert [i.title for i in items_service.list_active(ItemType.TASK)] == ["Exportier mich"]
