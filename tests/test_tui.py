"""Smoke tests for the terminal frontend.

The outbox worker is switched off (run_worker_loop=False) so no test touches
Ollama; captures are asserted on the queue instead of on their result.
"""

from datetime import datetime, timedelta

import pytest
from textual.widgets import Static

from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, ItemType
from mindunload.i18n import t
from mindunload.services import capture as capture_service
from mindunload.services import items as items_service
from mindunload.services import stream
from mindunload.tui.app import MindUnloadApp
from mindunload.tui.views.chat import ChatView
from mindunload.tui.views.today import TodayView

pytest.importorskip("textual")


def app() -> MindUnloadApp:
    return MindUnloadApp(run_worker_loop=False)


def _today_at(hour: int) -> datetime:
    return datetime.now().replace(hour=hour, minute=0, second=0, microsecond=0)


@pytest.mark.asyncio
async def test_today_lists_the_day_as_one_timeline():
    """Appointments and due tasks share one list, in time order — the day is
    listed once, as in the GUI, not once per kind."""
    # Fixed hours of today, not now+n: "in two hours" is tomorrow late in the
    # evening, and the dashboard is about the day, not the next 24 h.
    items_service.create(type=ItemType.TASK, title="Steuer machen", due_at=_today_at(10))
    items_service.create(type=ItemType.APPOINTMENT, title="Standup", due_at=_today_at(9))

    async with app().run_test() as pilot:
        today = pilot.app.query_one("#today", TodayView)
        await today.refresh_view()
        titles = [str(entry.query_one("Static").render()) for entry in today.query("#plan-list > ListItem")]
        assert len(titles) == 2
        assert "Standup" in titles[0]  # the earlier entry leads
        assert "Steuer machen" in titles[1]
        assert today.query_one("#today-empty").has_class("hidden")


@pytest.mark.asyncio
async def test_today_ticks_a_task_off_from_its_line():
    task = items_service.create(type=ItemType.TASK, title="Rechnung schreiben", due_at=_today_at(9))
    async with app().run_test() as pilot:
        today = pilot.app.query_one("#today", TodayView)
        await today.refresh_view()
        today.query_one("#plan-list").index = 0
        await today.action_toggle_done()
        assert items_service.get(task.id).done is True


@pytest.mark.asyncio
async def test_today_subtitle_states_the_day():
    async with app().run_test() as pilot:
        today = pilot.app.query_one("#today", TodayView)
        await today.refresh_view()
        assert str(datetime.now().year) in today.subtitle


@pytest.mark.asyncio
async def test_today_shows_empty_state_without_items():
    async with app().run_test() as pilot:
        today = pilot.app.query_one("#today", TodayView)
        assert not today.query_one("#today-empty").has_class("hidden")
        assert today.query_one("#plan-list").has_class("hidden")


@pytest.mark.asyncio
async def test_chat_send_enqueues_and_keeps_the_mode():
    async with app().run_test() as pilot:
        # up + enter on the sidebar: chat sits above the groups, the app starts
        # on Today. The PLANEN heading in between is stepped over, not selected.
        await pilot.press("up", "enter")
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
        chat.query_one("#mode").value = CaptureMode.ASK.value  # its mode, its transcript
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
        chat.query_one("#mode").value = CaptureMode.ASK.value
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
        chat.query_one("#mode").value = CaptureMode.ASK.value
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
            nav.index = pilot.app.row_of(index)
            await pilot.pause()
            visible = [
                widget_id
                for _key, widget_id in pilot.app.nav
                if not pilot.app.query_one(f"#{widget_id}").has_class("hidden")
            ]
            assert visible == [pilot.app.nav[index][1]]


@pytest.mark.asyncio
async def test_the_sidebar_groups_the_destinations_like_the_gui():
    """Chat above the groups, then PLANEN / DENKEN / SYSTEM — the GUI's order."""
    from mindunload.tui.app import NavGroup, NavRow

    async with app().run_test() as pilot:
        rows = list(pilot.app.query_one("#nav").children)
        assert [r.nav_key for r in rows if isinstance(r, NavRow)] == [
            "nav.chat",
            "nav.today",
            "nav.appointments",
            "nav.tasks",
            "nav.ideas",
            "nav.goals",
            "nav.wiki",
            "nav.inference",
            "nav.settings",
        ]
        assert [rows.index(r) for r in rows if isinstance(r, NavGroup)] == [1, 5, 9]


@pytest.mark.asyncio
async def test_arrowing_steps_over_a_group_heading():
    async with app().run_test() as pilot:
        nav = pilot.app.query_one("#nav")
        nav.index = pilot.app.row_of(3)  # tasks, the last entry under PLANEN
        await pilot.pause()
        await pilot.press("down")  # DENKEN sits in between
        await pilot.pause()
        assert pilot.app.nav[pilot.app._rows[nav.index]][1] == "ideas"

        await pilot.press("up")
        await pilot.pause()
        assert pilot.app.nav[pilot.app._rows[nav.index]][1] == "tasks"


@pytest.mark.asyncio
async def test_the_sidebar_carries_live_counts():
    items_service.create(type=ItemType.TASK, title="Eine Aufgabe")
    items_service.create(type=ItemType.TASK, title="Noch eine")
    async with app().run_test() as pilot:
        pilot.app._update_counts()
        row = pilot.app.query_one("#nav-tasks")
        assert "2" in str(row.query_one(Static).render())
