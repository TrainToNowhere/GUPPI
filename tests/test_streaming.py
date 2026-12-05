"""Streamed answers: client chunks, live buffer, worker lifecycle.

The point of streaming here is the wait: on the target-class CPU an answer takes
tens of seconds, so it has to be readable while it is written. What matters is
therefore that the chunks reach the buffer BEFORE the capture is DONE, and that
nothing about the finished result changes.
"""

from conftest import FakeLlmClient

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from guppi.llm.schemas import AskQuery
from guppi.services import capture as capture_service
from guppi.services import stream


# --- buffer + worker ------------------------------------------------------


class StreamingSpy(FakeLlmClient):
    """Records what the live buffer holds while the answer is being written."""

    def __init__(self, responses, capture_id: int):
        super().__init__(responses)
        self.capture_id = capture_id
        self.seen: list[str] = []

    def generate(self, feature, system, user, model, think=False, on_token=None):
        def spy(chunk: str) -> None:
            on_token(chunk)
            self.seen.append(stream.get(self.capture_id))

        return super().generate(
            feature, system, user, model, think, spy if on_token else None
        )


def test_worker_fills_the_live_buffer_before_the_capture_is_done():
    capture = capture_service.enqueue("Was steht im August an?", CaptureMode.ASK)
    answer = "Am 12.08. steht das Review mit Weber an."
    client = StreamingSpy(
        {"ask_query": [AskQuery(keywords=["August"])], "ask_answer": [answer]}, capture.id
    )

    assert worker.process_one(client) is True

    # The buffer grew while the capture was still PROCESSING …
    assert len(client.seen) > 1
    assert client.seen[0] and answer.startswith(client.seen[0])
    assert client.seen[-1] == answer
    # … and it is gone once the answer is stored, so no bubble keeps stale text.
    assert stream.get(capture.id) == ""
    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.DONE
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        assert message.summary_json["answer"] == answer


def test_failed_capture_leaves_no_buffer_behind():
    capture = capture_service.enqueue("kaputt", CaptureMode.ASK)
    client = FakeLlmClient({"ask_query": [RuntimeError("server down")]})

    assert worker.process_one(client) is True

    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.FAILED
    assert stream.get(capture.id) == ""


# --- the entries an answer is read from, shown before it is written (task 1523) ---


class FoundSpy(FakeLlmClient):
    """Records what the live buffer says was found at the moment the answer starts."""

    def __init__(self, responses, capture_id: int):
        super().__init__(responses)
        self.capture_id = capture_id
        self.found_at_start = None

    def generate(self, feature, system, user, model, think=False, on_token=None):
        if feature == "ask_answer":
            self.found_at_start = stream.found(self.capture_id)
        return super().generate(feature, system, user, model, think, on_token)


def test_the_entries_read_are_live_before_the_answer_and_stay_with_it():
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    note = items_service.create(type=ItemType.NOTE, title="Zugspitze Budget", notes="48000 Euro")
    capture = capture_service.enqueue("Wie hoch ist das Budget der Zugspitze?", CaptureMode.ASK)
    client = FoundSpy(
        {"ask_query": [AskQuery(keywords=["Zugspitze"])], "ask_answer": ["48000 Euro."]}, capture.id
    )

    assert worker.process_one(client) is True

    assert client.found_at_start["entries"][0] == {
        "id": note.id, "title": "Zugspitze Budget", "type": "NOTE", "summary": None, "summary_stale": False,
    }
    assert client.found_at_start["total"] >= 1
    assert stream.found(capture.id) is None  # gone with the capture
    with session() as s:
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        assert message.summary_json["found"] == client.found_at_start


def test_the_found_list_shows_a_few_and_counts_all():
    from guppi.ask import FOUND_SHOWN
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    for index in range(FOUND_SHOWN + 3):
        items_service.create(type=ItemType.NOTE, title=f"Zugspitze {index}", notes="Gipfel")
    capture = capture_service.enqueue("Was weiß ich über die Zugspitze?", CaptureMode.ASK)
    client = FoundSpy({"ask_query": [AskQuery(keywords=["Zugspitze"])], "ask_answer": ["Viel."]}, capture.id)

    worker.process_one(client)

    assert len(client.found_at_start["entries"]) == FOUND_SHOWN
    assert client.found_at_start["total"] == FOUND_SHOWN + 3


def test_the_live_endpoint_carries_the_found_entries():
    from fastapi.testclient import TestClient

    from guppi.web.app import create_app

    capture = capture_service.enqueue("Frage", CaptureMode.ASK)
    stream.collector(capture.id)
    stream.publish_found(capture.id, {"entries": [{"id": 1, "title": "A", "type": "NOTE"}], "total": 1})
    try:
        live = TestClient(create_app()).get("/api/chat/live").json()["active"]
        assert live["found"] == {"entries": [{"id": 1, "title": "A", "type": "NOTE"}], "total": 1}
    finally:
        stream.finish(capture.id)
