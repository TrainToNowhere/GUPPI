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
