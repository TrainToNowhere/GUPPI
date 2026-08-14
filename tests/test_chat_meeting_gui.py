"""The Flet chat's side of a recorded meeting.

No page, no window: the view is built against a stub page, which is enough to
catch the two things that actually break here — a bubble that cannot be built
at all, and an accept that does not write what stands in the boxes.
"""

from __future__ import annotations

import flet as ft
import pytest

from mindunload.db.engine import session
from mindunload.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    ItemType,
)
from mindunload.services import capture as capture_service
from mindunload.services import items as items_service
from mindunload.ui.views.chat import (
    BUBBLE_WIDTH,
    DRAFT_BUBBLE_WIDTH,
    ChatView,
    format_clock,
)


class FakePage:
    """Just enough page: the chat schedules tasks, snackbars and updates."""

    def __init__(self) -> None:
        self.overlay: list = []
        self.snackbars: list = []

    def run_task(self, handler, *args):
        # The scroll/stream loops are not under test; close the coroutine so it
        # is never left un-awaited.
        handler(*args).close()

    def open(self, control) -> None:
        self.snackbars.append(control)

    def close(self, control) -> None:
        pass

    def update(self) -> None:
        pass


def _drafted(**capture_fields) -> tuple[ChatView, FakePage, int]:
    capture = capture_service.enqueue(
        "also guten morgen ähm das budget bleibt bei 40k",
        CaptureMode.MEETING,
        **capture_fields,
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
    page = FakePage()
    view = ChatView(page)
    view.mode_dd.value = CaptureMode.MEETING.value  # its mode, its transcript
    view.refresh()
    return view, page, message_id


@pytest.mark.parametrize(
    "seconds, shown", [(0, "0:00"), (95, "1:35"), (3725, "1:02:05")]
)
def test_a_recording_is_labelled_with_its_length(seconds, shown):
    assert format_clock(seconds) == shown


def test_the_bubble_of_a_recording_can_be_built():
    view, _page, _message_id = _drafted(audio_path="/tmp/meeting-test.wav", audio_seconds=95)

    # Two bubbles: the recording and the draft it produced.
    assert len(view.messages.controls) == 3  # + the scroll anchor
    texts = _all_text(view.messages.controls)
    assert any("1:35" in text for text in texts)


def test_the_draft_is_editable_and_accepting_writes_what_stands_in_the_boxes():
    view, page, message_id = _drafted()

    fields = [c for c in _all_controls(view.messages.controls) if isinstance(c, ft.TextField)]
    title_tf, text_tf = fields[0], fields[1]
    assert title_tf.value == "Sprint-Planung"
    assert text_tf.value == "## Budget\n40k."

    text_tf.value = "## Budget\n40k, korrigiert."
    text_tf.on_change(None)  # what typing does
    view._accept_draft(message_id)

    notes = items_service.list_active(ItemType.NOTE)
    assert [n.title for n in notes] == ["Sprint-Planung"]
    assert "korrigiert" in notes[0].notes
    assert page.snackbars  # the user is told where it went


def _bubble_widths(view: ChatView) -> list[int]:
    """The width of every bubble in the transcript, in order."""
    return [
        control.controls[0].width
        for control in view.messages.controls
        if isinstance(control, ft.Row) and control.controls
    ]


def test_the_draft_gets_twice_the_width_of_a_bubble():
    """A draft is a wiki page being edited, not a turn of the conversation."""
    view, _page, _message_id = _drafted()

    user_bubble, draft_bubble = _bubble_widths(view)
    assert user_bubble == BUBBLE_WIDTH
    assert draft_bubble == DRAFT_BUBBLE_WIDTH == 2 * BUBBLE_WIDTH


def test_the_draft_never_grows_past_the_chat_column():
    """The window goes down to 1100 px — a bubble sticking out past the edge
    takes its “file it” button off-screen with it."""
    view, page, _message_id = _drafted()
    page.width = 1100

    view.refresh()

    assert _bubble_widths(view)[1] < DRAFT_BUBBLE_WIDTH
    assert _bubble_widths(view)[1] >= BUBBLE_WIDTH


def test_an_edit_survives_a_rebuild_of_the_transcript():
    view, _page, _message_id = _drafted()
    text_tf = [c for c in _all_controls(view.messages.controls) if isinstance(c, ft.TextField)][1]
    text_tf.value = "halb getippt"
    text_tf.on_change(None)

    view.refresh()  # what the outbox worker triggers on every result

    rebuilt = [c for c in _all_controls(view.messages.controls) if isinstance(c, ft.TextField)][1]
    assert rebuilt.value == "halb getippt"
    assert items_service.list_active(ItemType.NOTE) == []  # still only a draft


def test_playing_a_recording_whose_file_is_gone_says_so():
    view, page, _message_id = _drafted(audio_path="/tmp/does-not-exist.wav", audio_seconds=12)
    capture_id = capture_service.get(1).id

    view._toggle_playback(capture_id)

    assert page.snackbars
    assert view._playing is None
    assert page.overlay == []  # no player left behind for a file that is not there


# --- helpers ---------------------------------------------------------------


def _all_controls(controls) -> list:
    found = []
    for control in controls:
        found.append(control)
        for attribute in ("controls", "content"):
            child = getattr(control, attribute, None)
            if isinstance(child, list):
                found += _all_controls(child)
            elif isinstance(child, ft.Control):
                found += _all_controls([child])
    return found


def _all_text(controls) -> list[str]:
    return [c.value for c in _all_controls(controls) if isinstance(c, ft.Text) and c.value]
