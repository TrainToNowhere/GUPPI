"""Asking a question must never write anything.

Two separate guarantees, because they can break independently:
  * the ASK pipeline itself only reads;
  * the worker actually routes an ASK capture to it.
"""

from __future__ import annotations

from conftest import FakeLlmClient

from workplanner import worker
from workplanner.db.models import CaptureMode, ItemType
from workplanner.llm.schemas import AskQuery
from workplanner.pipeline import Pipeline
from workplanner.services import capture as capture_service
from workplanner.services import items as items_service


def _ask_client() -> FakeLlmClient:
    return FakeLlmClient(
        {
            "ask_query": [AskQuery(period_start=None, period_end=None, keywords=["Termine"])],
            "ask_answer": ["Heute stehen keine Termine an."],
        }
    )


def _all_items() -> list:
    return [i for kind in ItemType for i in items_service.list_active(kind)]


def test_process_ask_creates_no_items():
    items_service.create(type=ItemType.TASK, title="bestehende Aufgabe")
    before = len(_all_items())

    summary = Pipeline(_ask_client()).process_ask("welche termine sind heute geplant")

    assert summary.get("answer")
    assert not summary.get("created"), summary.get("created")
    assert len(_all_items()) == before


def test_the_worker_routes_an_ask_capture_to_the_ask_pipeline():
    before = len(_all_items())
    capture_service.enqueue("welche termine sind heute geplant", CaptureMode.ASK)
    client = _ask_client()

    assert worker.process_one(client) is True

    assert len(_all_items()) == before, "asking a question created an entry"
    rows = capture_service.history()
    assert rows and rows[-1][1] is not None
    summary = rows[-1][1].summary_json
    assert summary.get("answer")
    assert not summary.get("created")


def test_the_router_is_never_consulted_in_ask_mode():
    """A question must not even reach the extractor: the router deciding
    `new_items` on a question is exactly how entries used to appear."""
    capture_service.enqueue("was steht heute an", CaptureMode.ASK)
    client = _ask_client()

    assert worker.process_one(client) is True

    features = [feature for feature, _ in client.calls]
    assert "router" not in features, features
    assert "parse_items" not in features, features


def test_the_chat_keeps_the_chosen_mode_after_sending():
    """The reset to CAPTURE is what turned a second question into a capture.

    Driven at the service level, since that is where the mode is committed: two
    sends in a row must both arrive as ASK.
    """
    capture_service.enqueue("welche termine sind heute geplant", CaptureMode.ASK)
    capture_service.enqueue("und morgen", CaptureMode.ASK)

    modes = [c.mode for c, _ in capture_service.history()]
    assert modes == [CaptureMode.ASK, CaptureMode.ASK], modes


def test_the_chat_view_sends_with_the_selected_mode_and_keeps_it():
    """Drive the desktop view itself: this is where the reset lived."""
    from workplanner.ui.views.chat import ChatView

    view = ChatView(_StubPage())
    view.mode_dd.value = CaptureMode.ASK.value
    view.input_tf.value = "welche termine sind heute geplant"

    view._send(None)

    sent = capture_service.history()[-1][0]
    assert sent.mode is CaptureMode.ASK
    assert view.mode_dd.value == CaptureMode.ASK.value, "the view reset the mode again"


class _StubPage:
    """Just enough page for ChatView to run outside a window."""

    def __init__(self):
        self.overlay = []

    def run_task(self, *_args, **_kwargs):
        return None

    def update(self, *_args, **_kwargs):
        return None

    def open(self, *_args, **_kwargs):
        return None

    def close(self, *_args, **_kwargs):
        return None
