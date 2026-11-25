"""The two phases of an answer, measured apart: reading the prompt (pp/s) and writing the answer (tg/s).

Ollama reports both durations in every answer (`prompt_eval_duration`, `eval_duration`, nanoseconds). colibri
reports only token counts, so its calls are streamed and timed here: the first delta ends the prompt phase, the
last one ends the writing. OpenRouter stays unmeasured — its first byte also carries the network and the
provider's queue, and a number that mixes those in would pass for an engine speed.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from guppi.db.engine import session
from guppi.db.models import InferenceLog
from guppi.llm import colibri, openrouter
from guppi.llm.client import OllamaClient, log_inference
from guppi.services import settings
from guppi.web.app import create_app

MS = 1_000_000  # nanoseconds per millisecond
REAL_IDLE = colibri._idle


class Answer(BaseModel):
    title: str


def _last() -> InferenceLog:
    with session() as s:
        return s.query(InferenceLog).order_by(InferenceLog.id.desc()).first()


class FakeOllama:
    def __init__(self, answers: list):
        self.answers = answers

    def show(self, model):
        return {"capabilities": []}

    def chat(self, **kwargs):
        return self.answers.pop(0)


def ollama(*answers) -> OllamaClient:
    client = OllamaClient("http://localhost:11434")
    client._client = FakeOllama(list(answers))
    return client


# --- Ollama ------------------------------------------------------------------


def test_an_ollama_answer_logs_both_phases():
    ollama({"message": {"content": "Hallo"}, "prompt_eval_count": 400, "eval_count": 50,
            "prompt_eval_duration": 800 * MS, "eval_duration": 2_500 * MS}).generate("chat", "s", "u", "gemma")

    row = _last()
    assert (row.prompt_ms, row.generation_ms) == (800, 2_500)


def test_a_streamed_ollama_answer_takes_the_phases_from_the_final_chunk():
    ollama(iter([
        {"message": {"content": "Hal"}},
        {"message": {"content": "lo"}, "done": True, "prompt_eval_count": 40, "eval_count": 2,
         "prompt_eval_duration": 120 * MS, "eval_duration": 90 * MS},
    ])).generate("chat", "s", "u", "gemma", on_token=lambda _: None)

    assert (_last().prompt_ms, _last().generation_ms) == (120, 90)


def test_a_repaired_ollama_answer_sums_the_phases_of_both_rounds():
    ollama(
        {"message": {"content": "kein json"}, "prompt_eval_count": 100, "eval_count": 5,
         "prompt_eval_duration": 200 * MS, "eval_duration": 100 * MS},
        {"message": {"content": '{"title": "x"}'}, "prompt_eval_count": 150, "eval_count": 6,
         "prompt_eval_duration": 300 * MS, "eval_duration": 120 * MS},
    ).structured("parse_items", "s", "u", Answer, "gemma")

    row = _last()
    assert (row.prompt_tokens, row.output_tokens, row.prompt_ms, row.generation_ms) == (250, 11, 500, 220)


def test_an_ollama_answer_without_durations_leaves_them_unknown():
    ollama({"message": {"content": "Hallo"}, "prompt_eval_count": 4, "eval_count": 1}).generate("chat", "s", "u", "g")

    assert (_last().prompt_ms, _last().generation_ms) == (None, None)


# --- colibri -------------------------------------------------------------------


class Clock:
    now = 10.0


class Stream:
    """Server-sent events; `at` moves the clock before a line arrives, as a real server takes its time."""

    status_code = 200
    text = ""

    def __init__(self, lines: list[str], at: dict[int, float] | None = None):
        self._lines = lines
        self._at = at or {}

    def iter_lines(self):
        for index, line in enumerate(self._lines):
            if index in self._at:
                Clock.now = self._at[index]
            yield line.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        pass


def sse(*pieces: str, usage: dict, at: dict[int, float] | None = None) -> Stream:
    lines = ["data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) for piece in pieces]
    lines.append("data: " + json.dumps({"choices": [], "usage": usage}))
    lines.append("data: [DONE]")
    return Stream(lines, at)


@pytest.fixture
def colibri_server(monkeypatch):
    """colibri switched on; every request answers with the next stream; a clock that ticks per event."""
    settings.set("colibri_base_url", colibri.DEFAULT_BASE_URL)
    colibri.forget_grammar_support()
    sent: list[dict] = []
    queue: list = []

    def fake_post(url, headers=None, json=None, timeout=None, stream=False):  # noqa: A002
        sent.append(dict(payload=json, stream=stream))
        return queue.pop(0)

    monkeypatch.setattr(openrouter.requests, "post", fake_post)
    # an idle server unless a test says otherwise — never the real one on this machine
    monkeypatch.setattr(colibri, "_idle", lambda base: True)
    return SimpleNamespace(sent=sent, queue=queue)


def test_every_colibri_call_is_streamed_so_its_phases_can_be_timed(colibri_server, monkeypatch):
    # posted at 10.0 s, the first piece arrives at 12.0 s, the second (the last one) at 13.0 s
    Clock.now = 10.0
    colibri_server.queue.append(sse('{"title": ', '"Zahnarzt"}', usage={"prompt_tokens": 300, "completion_tokens": 8},
                                    at={0: 12.0, 1: 13.0}))
    monkeypatch.setattr(openrouter.time, "monotonic", lambda: Clock.now)

    answer = colibri.client().structured("parse_items", "s", "u", Answer, "colibri/qwen3.6-colibri")

    assert answer.title == "Zahnarzt"
    assert colibri_server.sent[0]["stream"] is True
    assert colibri_server.sent[0]["payload"]["stream_options"] == {"include_usage": True}
    row = _last()
    assert (row.prompt_ms, row.generation_ms) == (2_000, 1_000)
    assert (row.prompt_tokens, row.output_tokens) == (300, 8)


def test_a_streamed_colibri_answer_still_reaches_the_caller(colibri_server):
    colibri_server.queue.append(sse("Hal", "lo", usage={"prompt_tokens": 5, "completion_tokens": 2}))
    pieces: list[str] = []

    text = colibri.client().generate("chat", "s", "u", "colibri/q", on_token=pieces.append)

    assert (text, pieces) == ("Hallo", ["Hal", "lo"])
    assert _last().prompt_ms is not None and _last().generation_ms is not None


# --- OpenRouter ------------------------------------------------------------------


def test_an_openrouter_call_has_no_phases(monkeypatch):
    def fake_post(url, headers=None, json=None, timeout=None, stream=False):  # noqa: A002
        return SimpleNamespace(status_code=200, text="", json=lambda: {
            "choices": [{"message": {"content": "Hallo"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        })

    monkeypatch.setattr(openrouter.requests, "post", fake_post)
    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "u", "local")

    assert (_last().prompt_ms, _last().generation_ms) == (None, None)


# --- the statistics ----------------------------------------------------------------


def stats() -> dict:
    return TestClient(create_app()).get("/api/stats", params={"period": "7d"}).json()["ai"]


def test_pp_and_tg_per_second_are_ratios_of_sums_over_timed_calls():
    log_inference("chat", "gemma", 3_000, 400, 50, prompt_ms=800, generation_ms=2_000)
    log_inference("chat", "gemma", 3_000, 200, 50, prompt_ms=400, generation_ms=3_000)
    log_inference("chat", "gemma", 9_000, 900, 90)  # an old row: no phases, so it counts for neither

    ai = stats()

    (model,) = ai["models"]
    assert model["prompt_per_s"] == pytest.approx(500.0)  # 600 tokens / 1.2 s
    assert model["generation_per_s"] == pytest.approx(20.0)  # 100 tokens / 5 s
    (feature,) = ai["features"]
    assert (feature["prompt_per_s"], feature["generation_per_s"]) == (pytest.approx(500.0), pytest.approx(20.0))
    assert sorted((r["prompt_per_s"], r["generation_per_s"]) for r in ai["recent"] if r["prompt_per_s"]) == [
        (pytest.approx(500.0), pytest.approx(16.7)), (pytest.approx(500.0), pytest.approx(25.0)),
    ]
    assert [r["prompt_per_s"] for r in ai["recent"]].count(None) == 1


# --- a colibri that is busy with someone else (E71) --------------------------------


def _health(monkeypatch, active: int, queued: int = 0, fail: bool = False) -> list[str]:
    asked: list[str] = []
    monkeypatch.setattr(colibri, "_idle", REAL_IDLE)

    def fake_get(url, timeout=None):
        asked.append(url)
        if fail:
            raise openrouter.requests.ConnectionError("no health")
        return SimpleNamespace(status_code=200, json=lambda: {"scheduler": {"active": active, "queued": queued}})

    monkeypatch.setattr(colibri.requests, "get", fake_get)
    return asked


def test_a_busy_colibri_leaves_the_prompt_phase_unmeasured(colibri_server, monkeypatch):
    """Time to the first token then includes waiting behind another client's request
    (measured: a 19 899-token prompt from another program held colibri for minutes)."""
    asked = _health(monkeypatch, active=1)
    colibri_server.queue.append(sse("Hal", "lo", usage={"prompt_tokens": 5, "completion_tokens": 2}))

    colibri.client().generate("chat", "s", "u", "colibri/q")

    assert asked == ["http://127.0.0.1:8000/health"]
    assert _last().prompt_ms is None
    assert _last().generation_ms is not None  # one request at a time: nobody waits once it writes


def test_an_idle_colibri_measures_both_phases(colibri_server, monkeypatch):
    _health(monkeypatch, active=0)
    colibri_server.queue.append(sse("Hal", "lo", usage={"prompt_tokens": 5, "completion_tokens": 2}))

    colibri.client().generate("chat", "s", "u", "colibri/q")

    assert _last().prompt_ms is not None and _last().generation_ms is not None


def test_a_colibri_whose_state_is_unknown_leaves_the_prompt_phase_unmeasured(colibri_server, monkeypatch):
    _health(monkeypatch, active=0, fail=True)
    colibri_server.queue.append(sse("Hal", "lo", usage={"prompt_tokens": 5, "completion_tokens": 2}))

    assert colibri.client().generate("chat", "s", "u", "colibri/q") == "Hallo"
    assert _last().prompt_ms is None
