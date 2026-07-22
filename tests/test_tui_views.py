"""Behaviour tests for the ported TUI views.

The outbox worker is off everywhere (run_worker_loop=False) so nothing here
reaches Ollama; the AI-driven views are tested through their state, not through
a live model.
"""

import asyncio
import threading
from datetime import datetime, timedelta

import pytest

from workplanner.db.models import ItemType, Priority
from workplanner.services import items as items_service
from workplanner.tui.app import WorkPlannerApp
from workplanner.tui.screens.item_dialog import NO_VALUE, ItemDialog
from workplanner.tui.views.appointments import AppointmentsView, DayRow
from workplanner.tui.views.categories import CategoriesView
from workplanner.tui.views.items_list import ItemsListView

pytest.importorskip("textual")


def app() -> WorkPlannerApp:
    return WorkPlannerApp(run_worker_loop=False)


async def goto(pilot, widget_id: str):
    """Select a view by its widget id and give it focus, as Enter on the sidebar does."""
    index = [wid for _key, wid in pilot.app.nav].index(widget_id)
    pilot.app.query_one("#nav").index = index
    await pilot.pause()
    pilot.app._enter_view(index)
    await pilot.pause()
    return pilot.app.query_one(f"#{widget_id}")


# --- item list ------------------------------------------------------------


@pytest.mark.asyncio
async def test_task_list_toggles_done_and_archives():
    items_service.create(type=ItemType.TASK, title="Angebot schreiben")
    async with app().run_test() as pilot:
        view = await goto(pilot, "tasks")
        assert isinstance(view, ItemsListView)
        assert view.list_view.index == 0

        await pilot.press("space")
        assert items_service.list_active(ItemType.TASK)[0].done is True
        await pilot.press("space")
        assert items_service.list_active(ItemType.TASK)[0].done is False

        await pilot.press("a")
        assert items_service.list_active(ItemType.TASK) == []
        assert not view.query_one("#tasks-empty").has_class("hidden")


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
async def test_appointment_weeks_show_free_days_and_entries():
    when = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)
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


# --- categories -----------------------------------------------------------


@pytest.mark.asyncio
async def test_categories_drill_down_and_back():
    items_service.create(type=ItemType.TASK, title="Rechnung", category="Buchhaltung")
    items_service.create(type=ItemType.NOTE, title="Notiz", category="Buchhaltung")
    items_service.create(type=ItemType.TASK, title="Anderes", category="Privat")

    async with app().run_test() as pilot:
        view = await goto(pilot, "categories-view")
        assert isinstance(view, CategoriesView)
        labels = [str(row.query_one("Static").render()) for row in view.query_one("#categories").children]
        assert any("Buchhaltung" in label and "(2)" in label for label in labels)

        view.query_one("#categories").index = [
            i for i, label in enumerate(labels) if "Buchhaltung" in label
        ][0]
        await view.action_open()
        await pilot.pause()

        assert view.selected == "Buchhaltung"
        entries = [str(row.query_one("Static").render()) for row in view.query_one("#categories").children]
        assert len(entries) == 2
        assert not view.query_one("#category-header").has_class("hidden")

        await view.action_back()
        await pilot.pause()
        assert view.selected is None


# --- voice ----------------------------------------------------------------


class FakeVoice:
    """Stands in for VoiceCapture: records what the view asked it to do."""

    def __init__(self, unavailable: str | None = None) -> None:
        self.recording = False
        self.unavailable = unavailable
        self.calls: list[str] = []
        self.on_captured = None
        self.on_error = None

    def begin_recording(self) -> None:
        from workplanner.services.voice import VoiceUnavailable

        self.calls.append("begin")
        if self.unavailable:
            raise VoiceUnavailable(self.unavailable)
        self.recording = True

    def finish_recording(self) -> None:
        self.calls.append("finish")
        self.recording = False


async def chat_with_fake_voice(pilot, unavailable: str | None = None):
    view = await goto(pilot, "chat")
    view.voice = FakeVoice(unavailable)
    return view


@pytest.mark.parametrize("trigger", ["f2", "ctrl+r"])
@pytest.mark.asyncio
async def test_both_keys_start_and_stop_recording(trigger):
    """F2 alone is not enough — IDE terminals swallow function keys."""
    async with app().run_test() as pilot:
        chat = await chat_with_fake_voice(pilot)

        await pilot.press(trigger)
        assert chat.voice.calls == ["begin"]
        assert chat.voice.recording is True
        assert not chat.query_one("#voice-status").has_class("hidden")

        await pilot.press(trigger)
        assert chat.voice.calls == ["begin", "finish"]
        assert chat.voice.recording is False


@pytest.mark.asyncio
async def test_mic_button_toggles_recording_too():
    async with app().run_test() as pilot:
        chat = await chat_with_fake_voice(pilot)
        await pilot.click("#mic")
        assert chat.voice.calls == ["begin"]
        assert "■" in str(chat.query_one("#mic").label)

        await pilot.click("#mic")
        assert chat.voice.calls == ["begin", "finish"]
        assert "●" in str(chat.query_one("#mic").label)


@pytest.mark.asyncio
async def test_unavailable_voice_reports_instead_of_doing_nothing():
    async with app().run_test() as pilot:
        chat = await chat_with_fake_voice(pilot, unavailable="No module named 'sounddevice'")
        await pilot.press("f2")

        assert chat.voice.recording is False
        assert chat.query_one("#voice-status").has_class("hidden")
        assert "●" in str(chat.query_one("#mic").label)
        notifications = [str(n.message) for n in pilot.app._notifications]
        assert any("sounddevice" in message for message in notifications)


@pytest.mark.asyncio
async def test_transcription_result_lands_in_the_chat():
    """The service calls back from its transcription thread; the view has to
    survive that and show the new capture."""
    import numpy as np

    from workplanner.services import capture as capture_service

    async with app().run_test() as pilot:
        chat = await goto(pilot, "chat")
        chat.voice._transcribe = lambda audio: "Milch kaufen"

        done = asyncio.Event()
        original = chat.voice.on_captured
        chat.voice.on_captured = lambda: (original(), pilot.app.call_from_thread(done.set))

        thread = threading.Thread(
            target=chat.voice._transcribe_and_enqueue,
            args=([np.zeros((16000, 1), dtype="float32")],),
        )
        thread.start()
        await asyncio.wait_for(done.wait(), timeout=10)
        thread.join(timeout=5)
        await pilot.pause()

        assert [c.raw_text for c, _ in capture_service.history()] == ["Milch kaufen"]
        assert chat.query_one("#voice-status").has_class("hidden")


# --- focus ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_entering_any_view_moves_focus_out_of_the_sidebar():
    """Focus must land inside the view, otherwise its bindings never reach the
    footer and its keys do nothing."""
    async with app().run_test() as pilot:
        nav = pilot.app.query_one("#nav")
        for index, (_key, widget_id) in enumerate(pilot.app.nav):
            nav.index = index
            await pilot.pause()
            pilot.app._enter_view(index)
            await pilot.pause()
            focused = pilot.app.focused
            assert focused is not nav, f"{widget_id}: focus stayed on the sidebar"
            view = pilot.app.query_one(f"#{widget_id}")
            assert focused is view or focused in view.query("*"), f"{widget_id}: focus left the view"


# --- cleanup --------------------------------------------------------------


@pytest.mark.asyncio
async def test_cleanup_starts_with_a_hint_and_no_suggestions():
    async with app().run_test() as pilot:
        view = await goto(pilot, "cleanup-view")
        assert view.suggestions is None
        assert not view.running
        assert list(view.query_one("#suggestions").children) == []


# --- inference ------------------------------------------------------------


@pytest.mark.asyncio
async def test_inference_view_is_empty_without_logs():
    async with app().run_test() as pilot:
        view = await goto(pilot, "inference-view")
        assert not view.query_one("#inference-empty").has_class("hidden")
        assert view.query_one("#inference-table").has_class("hidden")


# --- settings -------------------------------------------------------------


@pytest.mark.asyncio
async def test_settings_save_writes_values_back():
    from workplanner.services import settings as settings_service

    async with app().run_test() as pilot:
        view = await goto(pilot, "settings-view")
        view.query_one("#ollama_base_url").value = "http://otherhost:11434"
        view.query_one("#briefing_time").value = "07:15"
        view.query_one("#language").value = "en"
        view.action_save()
        await pilot.pause()

        assert settings_service.get("ollama_base_url") == "http://otherhost:11434"
        assert settings_service.get("briefing_time") == "07:15"
        assert settings_service.get("language") == "en"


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
