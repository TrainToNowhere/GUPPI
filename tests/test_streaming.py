"""Streamed answers: client chunks, live buffer, worker lifecycle.

The point of streaming here is the wait: on the target-class CPU an answer takes
tens of seconds, so it has to be readable while it is written. What matters is
therefore that the chunks reach the buffer BEFORE the capture is DONE, and that
nothing about the finished result changes.
"""

from conftest import FakeLlmClient

from mindunload import worker
from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, InferenceLog
from mindunload.llm.client import OllamaClient
from mindunload.llm.schemas import AskQuery
from mindunload.services import capture as capture_service
from mindunload.services import stream


class FakeOllama:
    """Stand-in for ollama.Client: records the call, replays fixed chunks."""

    def __init__(self, chunks: list[dict]):
        self.chunks = chunks
        self.kwargs: dict = {}

    def show(self, model):
        return {"capabilities": []}

    def chat(self, **kwargs):
        self.kwargs = kwargs
        return iter(self.chunks)


def ollama_client(chunks: list[dict]) -> tuple[OllamaClient, FakeOllama]:
    client = OllamaClient("http://localhost:11434")
    fake = FakeOllama(chunks)
    client._client = fake
    return client, fake


# --- client ---------------------------------------------------------------


def test_generate_streams_chunks_and_still_returns_the_full_text():
    tokens: list[str] = []
    client, fake = ollama_client(
        [
            {"message": {"content": "Am 12.08. "}},
            {"message": {"content": "steht das Review an."}},
            {"message": {"content": ""}, "done": True, "prompt_eval_count": 120, "eval_count": 9},
        ]
    )

    answer = client.generate("ask_answer", "sys", "user", "qwen3:4b", on_token=tokens.append)

    assert answer == "Am 12.08. steht das Review an."
    assert tokens == ["Am 12.08. ", "steht das Review an."]
    assert fake.kwargs["stream"] is True


def test_streamed_call_logs_one_row_with_the_totals_of_the_final_chunk():
    client, _ = ollama_client(
        [
            {"message": {"content": "Antwort"}},
            {"message": {"content": ""}, "done": True, "prompt_eval_count": 120, "eval_count": 9},
        ]
    )
    client.generate("ask_answer", "sys", "user", "qwen3:4b", on_token=lambda chunk: None)

    with session() as s:
        rows = s.query(InferenceLog).all()
        assert len(rows) == 1
        assert (rows[0].feature, rows[0].prompt_tokens, rows[0].output_tokens) == ("ask_answer", 120, 9)


def test_thinking_is_not_streamed_into_the_answer():
    """A reasoning model emits its reasoning in `thinking` — that never belongs
    in a chat bubble, and must not end up in the stored answer either."""
    tokens: list[str] = []
    client, _ = ollama_client(
        [
            {"message": {"content": "", "thinking": "Der Nutzer fragt nach August …"}},
            {"message": {"content": "Nichts steht an."}},
            {"message": {"content": ""}, "done": True},
        ]
    )

    answer = client.generate("review", "sys", "user", "qwen3:14b", think=True, on_token=tokens.append)

    assert answer == "Nichts steht an."
    assert tokens == ["Nichts steht an."]


def test_without_on_token_the_call_is_not_streamed():
    """Structured calls and background generations must keep the single-shot
    path: partial JSON can neither be validated nor shown."""
    client = OllamaClient("http://localhost:11434")

    class SingleShot(FakeOllama):
        def chat(self, **kwargs):
            self.kwargs = kwargs
            return {"message": {"content": "Antwort"}, "prompt_eval_count": 5, "eval_count": 2}

    fake = SingleShot([])
    client._client = fake

    assert client.generate("day_plan", "sys", "user", "qwen3:4b") == "Antwort"
    assert "stream" not in fake.kwargs


# --- buffer + worker ------------------------------------------------------


class StreamingSpy(FakeLlmClient):
    """Records what the live buffer holds while the answer is being written."""

    def __init__(self, responses, capture_id: int):
        super().__init__(responses)
        self.capture_id = capture_id
        self.seen: list[str] = []

    def generate(self, feature, system, user, model, think=False, on_token=None, num_ctx=None):
        def spy(chunk: str) -> None:
            on_token(chunk)
            self.seen.append(stream.get(self.capture_id))

        return super().generate(
            feature, system, user, model, think, spy if on_token else None, num_ctx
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
    client = FakeLlmClient({"ask_query": [RuntimeError("ollama down")]})

    assert worker.process_one(client) is True

    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.FAILED
    assert stream.get(capture.id) == ""
