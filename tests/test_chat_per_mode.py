"""One transcript per mode.

Capturing, asking, reviewing and recording a meeting are four conversations
that share one input line. Read interleaved, none of them could be followed —
so the chat shows the mode on screen and nothing else, and clearing clears
exactly what is on screen.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, CaptureStatus
from mindunload.i18n import t
from mindunload.services import capture as capture_service

pytest.importorskip("textual")

from textual.widgets import Static  # noqa: E402

from mindunload.tui.app import MindUnloadApp  # noqa: E402
from mindunload.tui.views.chat import ChatView  # noqa: E402


def _done(text: str, mode: CaptureMode) -> Capture:
    capture = capture_service.enqueue(text, mode)
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.DONE
    return capture


# --- the service -----------------------------------------------------------


def test_history_returns_only_the_asked_for_mode():
    _done("Zahnarzt am Freitag", CaptureMode.CAPTURE)
    _done("Was steht heute an?", CaptureMode.ASK)
    _done("Wochenrückblick", CaptureMode.REVIEW)

    asked = capture_service.history(mode=CaptureMode.ASK)

    assert [c.raw_text for c, _m in asked] == ["Was steht heute an?"]
    assert len(capture_service.history()) == 3  # without a mode: everything, as before


def test_clearing_one_mode_leaves_the_others_alone():
    _done("Zahnarzt am Freitag", CaptureMode.CAPTURE)
    _done("Was steht heute an?", CaptureMode.ASK)

    removed = capture_service.clear_history(CaptureMode.ASK)

    assert removed == 1
    assert [c.mode for c, _m in capture_service.history()] == [CaptureMode.CAPTURE]


# --- the terminal chat -----------------------------------------------------


def app() -> MindUnloadApp:
    return MindUnloadApp(run_worker_loop=False)


@pytest.mark.asyncio
async def test_switching_the_mode_switches_the_transcript():
    _done("Zahnarzt am Freitag", CaptureMode.CAPTURE)
    _done("Was steht heute an?", CaptureMode.ASK)

    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        await chat.refresh_view()
        assert "Zahnarzt am Freitag" in _rendered(chat)
        assert "Was steht heute an?" not in _rendered(chat)

        chat.query_one("#mode").value = CaptureMode.ASK.value
        await pilot.pause()

        assert "Was steht heute an?" in _rendered(chat)
        assert "Zahnarzt am Freitag" not in _rendered(chat)


@pytest.mark.asyncio
async def test_an_empty_mode_says_it_is_empty():
    _done("Zahnarzt am Freitag", CaptureMode.CAPTURE)

    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        chat.query_one("#mode").value = CaptureMode.REVIEW.value
        await pilot.pause()

        assert "Rückblick" in _rendered(chat)  # the mode's name, in its empty line


@pytest.mark.asyncio
async def test_a_meeting_recording_stays_in_the_meeting_mode_on_screen():
    """The mic records with audio kept in whichever mode is on screen — a
    meeting is a meeting because that mode was already chosen, not because the
    button switches the chat there."""
    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        chat.query_one("#mode").value = CaptureMode.MEETING.value
        await pilot.pause()

        class _Recorder:
            recording = False
            mode = CaptureMode.CAPTURE
            elapsed_seconds = 0.0

            def begin_recording(self):
                self.recording = True

        chat.voice = _Recorder()
        chat.action_toggle_voice()
        await pilot.pause()

        assert chat.mode is CaptureMode.MEETING
        assert chat.voice.mode is CaptureMode.MEETING


@pytest.mark.asyncio
async def test_a_dictation_lands_in_the_mode_on_screen():
    """The mic types for you, so it types where you are looking."""
    async with app().run_test() as pilot:
        chat = pilot.app.query_one("#chat", ChatView)
        chat.query_one("#mode").value = CaptureMode.ASK.value
        await pilot.pause()

        class _Recorder:
            recording = False
            mode = CaptureMode.CAPTURE
            elapsed_seconds = 0.0

            def begin_recording(self):
                self.recording = True

        chat.voice = _Recorder()
        chat.action_toggle_voice()

        assert chat.voice.mode is CaptureMode.ASK


# --- the counter on the selector -------------------------------------------


def test_only_finished_results_of_other_modes_count_as_new():
    capture_service.mark_seen(CaptureMode.ASK, datetime(2026, 7, 29, 9, 0))
    _processed("Was steht heute an?", CaptureMode.ASK, at=datetime(2026, 7, 29, 10, 0))
    capture_service.enqueue("noch in Arbeit", CaptureMode.ASK)  # PENDING: nothing to read

    counts = capture_service.unseen_counts()

    assert counts[CaptureMode.ASK] == 1
    assert counts[CaptureMode.CAPTURE] == 0


def test_a_mode_nobody_has_opened_yet_starts_at_zero():
    """Per-mode transcripts must not greet an existing user with a badge for
    every answer they have ever read."""
    _processed("alte Antwort", CaptureMode.ASK, at=datetime(2026, 7, 29, 10, 0))

    assert capture_service.unseen_counts()[CaptureMode.ASK] == 0


def test_looking_at_a_transcript_clears_its_counter():
    capture_service.mark_seen(CaptureMode.ASK, datetime(2026, 7, 29, 9, 0))
    _processed("Was steht heute an?", CaptureMode.ASK, at=datetime(2026, 7, 29, 10, 0))
    assert capture_service.unseen_counts()[CaptureMode.ASK] == 1

    capture_service.mark_seen(CaptureMode.ASK)

    assert capture_service.unseen_counts()[CaptureMode.ASK] == 0


@pytest.mark.asyncio
async def test_the_selector_carries_the_count_of_the_other_modes():
    capture_service.mark_seen(CaptureMode.ASK, datetime(2026, 7, 29, 9, 0))
    _processed("Was steht heute an?", CaptureMode.ASK, at=datetime(2026, 7, 29, 10, 0))

    async with app().run_test() as pilot:
        # Really opened, not just built: a hidden chat is not being read, so it
        # must not clear anyone's badge.
        chat = await _goto_chat(pilot)  # sitting in "Erfassen"
        labels = dict(chat._mode_options)
        assert labels[t("chat.mode.ASK") + "  (1)"] == CaptureMode.ASK.value
        assert t("chat.mode.CAPTURE") in labels  # the mode on screen carries none

        chat.query_one("#mode").value = CaptureMode.ASK.value
        await pilot.pause()

        assert t("chat.mode.ASK") in dict(chat._mode_options)  # read, so no badge


async def _goto_chat(pilot) -> ChatView:
    """Select the chat in the sidebar, as Enter on it does."""
    index = [wid for _key, wid in pilot.app.nav].index("chat")
    pilot.app.query_one("#nav").index = pilot.app.row_of(index)
    await pilot.pause()
    pilot.app._enter_view(index)
    await pilot.pause()
    return pilot.app.query_one("#chat", ChatView)


def _processed(text: str, mode: CaptureMode, at: datetime) -> Capture:
    capture = capture_service.enqueue(text, mode)
    with session() as s:
        row = s.get(Capture, capture.id)
        row.status = CaptureStatus.DONE
        row.processed_at = at
    return capture


def _rendered(chat: ChatView) -> str:
    return " ".join(str(w.render()) for w in chat.query("#messages Static"))


# --- the desktop chat ------------------------------------------------------


def test_the_gui_chat_shows_and_clears_one_mode_at_a_time():
    from test_chat_meeting_gui import FakePage, _all_text

    from mindunload.ui.views.chat import ChatView as GuiChatView

    _done("Zahnarzt am Freitag", CaptureMode.CAPTURE)
    _done("Was steht heute an?", CaptureMode.ASK)

    view = GuiChatView(FakePage())
    view.refresh()
    assert any("Zahnarzt" in text for text in _all_text(view.messages.controls))

    view.mode_dd.value = CaptureMode.ASK.value
    view._mode_changed(None)
    texts = _all_text(view.messages.controls)
    assert any("Was steht heute an?" in text for text in texts)
    assert not any("Zahnarzt" in text for text in texts)

    view._clear(dialog=None)

    assert [c.mode for c, _m in capture_service.history()] == [CaptureMode.CAPTURE]


def test_the_gui_selector_carries_the_count_of_the_other_modes():
    from test_chat_meeting_gui import FakePage

    from mindunload.ui.views.chat import ChatView as GuiChatView

    capture_service.mark_seen(CaptureMode.ASK, datetime(2026, 7, 29, 9, 0))
    _processed("Was steht heute an?", CaptureMode.ASK, at=datetime(2026, 7, 29, 10, 0))

    view = GuiChatView(FakePage())
    view.refresh()  # sitting in "Erfassen"

    labels = {option.key: option.text for option in view.mode_dd.options}
    assert labels[CaptureMode.ASK.value] == t("chat.mode.ASK") + "  (1)"
    assert labels[CaptureMode.CAPTURE.value] == t("chat.mode.CAPTURE")

    view.mode_dd.value = CaptureMode.ASK.value
    view._mode_changed(None)

    labels = {option.key: option.text for option in view.mode_dd.options}
    assert labels[CaptureMode.ASK.value] == t("chat.mode.ASK")  # read, so no badge
