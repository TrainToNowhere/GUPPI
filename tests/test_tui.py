"""Smoke tests for the terminal frontend.

The outbox worker is switched off (run_worker_loop=False) so no test touches
Ollama; captures are asserted on the queue instead of on their result.
"""

from datetime import datetime, timedelta

import pytest

from workplanner.db.models import CaptureMode, CaptureStatus, ItemType
from workplanner.services import capture as capture_service
from workplanner.services import items as items_service
from workplanner.tui.app import WorkPlannerApp
from workplanner.tui.views.chat import ChatView
from workplanner.tui.views.today import TodayView

pytest.importorskip("textual")


def app() -> WorkPlannerApp:
    return WorkPlannerApp(run_worker_loop=False)


@pytest.mark.asyncio
async def test_today_lists_due_tasks_and_appointments():
    items_service.create(type=ItemType.TASK, title="Steuer machen", due_at=datetime.now() + timedelta(hours=2))
    items_service.create(type=ItemType.APPOINTMENT, title="Standup", due_at=datetime.now() + timedelta(hours=1))

    async with app().run_test() as pilot:
        today = pilot.app.query_one("#today", TodayView)
        await today.refresh_view()
        titles = [str(entry.query_one("Static").render()) for entry in today.query("#tasks > ListItem")]
        assert any("Steuer machen" in title for title in titles)
        assert not today.query_one("#appointments").has_class("hidden")
        assert today.query_one("#today-empty").has_class("hidden")


@pytest.mark.asyncio
async def test_today_shows_empty_state_without_items():
    async with app().run_test() as pilot:
        today = pilot.app.query_one("#today", TodayView)
        assert not today.query_one("#today-empty").has_class("hidden")
        assert today.query_one("#tasks").has_class("hidden")


@pytest.mark.asyncio
async def test_chat_send_enqueues_and_resets_mode():
    async with app().run_test() as pilot:
        # down + enter on the sidebar: switch to chat AND move focus into it
        await pilot.press("down", "enter")
        chat = pilot.app.query_one("#chat", ChatView)
        assert pilot.app.focused is chat.query_one("#chat-input")
        chat.query_one("#mode").value = CaptureMode.ASK.value

        chat.query_one("#chat-input").value = "Was steht heute an?"
        await pilot.press("enter")
        await pilot.pause()

        history = capture_service.history()
        assert len(history) == 1
        capture, _message = history[0]
        assert capture.raw_text == "Was steht heute an?"
        assert capture.mode == CaptureMode.ASK
        assert capture.status == CaptureStatus.PENDING
        # lesson learned #10: the mode falls back to CAPTURE after every send
        assert chat.query_one("#mode").value == CaptureMode.CAPTURE.value
        assert chat.query_one("#chat-input").value == ""


@pytest.mark.asyncio
async def test_chat_renders_pending_capture():
    capture_service.enqueue("Milch kaufen")
    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        await chat.refresh_view()
        rendered = " ".join(str(w.render()) for w in chat.query("#messages Static"))
        assert "Milch kaufen" in rendered


@pytest.mark.asyncio
async def test_worker_banner_follows_the_outbox_lock():
    async with app().run_test() as pilot:
        banner = pilot.app.query_one("#worker-banner")
        assert banner.has_class("hidden")

        await pilot.app._on_worker_active(False)  # another instance holds the lock
        await pilot.pause()
        assert not banner.has_class("hidden")

        await pilot.app._on_worker_active(True)  # it exited, we took over
        await pilot.pause()
        assert banner.has_class("hidden")


@pytest.mark.asyncio
async def test_navigation_shows_exactly_one_view_at_a_time():
    async with app().run_test() as pilot:
        nav = pilot.app.query_one("#nav")
        for index in range(len(pilot.app.nav)):
            nav.index = index
            await pilot.pause()
            visible = [
                widget_id
                for _key, widget_id in pilot.app.nav
                if not pilot.app.query_one(f"#{widget_id}").has_class("hidden")
            ]
            assert visible == [pilot.app.nav[index][1]]
