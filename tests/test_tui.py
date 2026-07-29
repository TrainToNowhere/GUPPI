"""Smoke tests for the terminal frontend.

The outbox worker is switched off (run_worker_loop=False) so no test touches
Ollama; captures are asserted on the queue instead of on their result.
"""

from datetime import datetime, timedelta

import pytest
from textual.widgets import Static

from workplanner.db.engine import session
from workplanner.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, ItemType
from workplanner.i18n import t
from workplanner.services import capture as capture_service
from workplanner.services import items as items_service
from workplanner.services import stream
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
async def test_chat_send_enqueues_and_keeps_the_mode():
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
        # The mode stays where the user put it. It used to fall back to CAPTURE,
        # which turned a follow-up question into a capture — and the router then
        # extracted an entry out of the question.
        assert chat.query_one("#mode").value == CaptureMode.ASK.value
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
async def test_chat_shows_the_answer_while_it_is_still_being_written():
    capture = capture_service.enqueue("Was steht heute an?", CaptureMode.ASK)
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.PROCESSING
    sink = stream.collector(capture.id)

    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        await chat.refresh_view()
        bubble = chat.query_one(f"#stream-{capture.id}", Static)
        assert t("chat.processing") in str(bubble.render())  # nothing streamed yet

        sink("Heute steht ")
        chat._tick_stream()  # the 0.2 s interval, without the wait
        assert "Heute steht" in str(bubble.render())

        sink("das Review an.")
        chat._tick_stream()
        assert "Heute steht das Review an." in str(bubble.render())

        # The capture finishes: the buffer goes, the last text must stay put
        # until the refresh replaces the bubble with the stored answer.
        stream.finish(capture.id)
        chat._tick_stream()
        assert "Heute steht das Review an." in str(bubble.render())


@pytest.mark.asyncio
async def test_brackets_in_a_streamed_answer_do_not_break_the_bubble():
    """A stream cuts text at arbitrary points, so a dangling "[" from a
    half-arrived "[Link](…)" is normal input. Rendering it as markup raised
    MarkupError on the timestamp that follows (measured against qwen3.5:4b)."""
    capture = capture_service.enqueue("Test", CaptureMode.ASK)
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.PROCESSING
    sink = stream.collector(capture.id)

    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        await chat.refresh_view()

        sink("Siehe [Link](https://x.de) und [")
        chat._tick_stream()
        assert "Siehe [Link](https://x.de) und [" in str(
            chat.query_one(f"#stream-{capture.id}", Static).render()
        )


@pytest.mark.asyncio
async def test_brackets_in_a_generated_title_do_not_break_the_bubble():
    """Same defect one step later: titles and reasons are model output too."""
    capture = capture_service.enqueue("Test")
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.DONE
        s.add(
            ChatMessage(
                capture_id=capture.id,
                summary_json={"created": [{"id": 1, "type": "TASK", "title": "Doku [WIP lesen"}]},
            )
        )

    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        await chat.refresh_view()
        rendered = " ".join(str(w.render()) for w in chat.query("#messages Static"))
        assert "Doku [WIP lesen" in rendered


@pytest.mark.asyncio
async def test_chat_picks_up_an_answer_that_starts_without_a_ui_event():
    """The worker claims a capture between two refreshes: nothing tells the view
    that an answer began, so the tick has to notice it and rebuild."""
    capture = capture_service.enqueue("Was steht heute an?", CaptureMode.ASK)

    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        await chat.refresh_view()
        assert not chat.query(f"#stream-{capture.id}")  # still PENDING

        with session() as s:  # the worker claims it and starts writing
            s.get(Capture, capture.id).status = CaptureStatus.PROCESSING
        stream.collector(capture.id)("Heute steht ")

        chat._tick_stream()  # notices the new answer, rebuilds
        await pilot.pause()
        chat._tick_stream()  # fills the bubble that now exists
        assert "Heute steht" in str(chat.query_one(f"#stream-{capture.id}", Static).render())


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
