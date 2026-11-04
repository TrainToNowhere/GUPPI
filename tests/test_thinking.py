"""Thinking is a bonus, not the task.

Some models (qwen3.5 among them) think before answering when asked to. On the
briefing prompt that went wrong in the worst way: 493 seconds, then an empty
answer — the reasoning had used up the window and the answer never started. The
client asks once more without thinking, which is the cheap way out.
"""

from __future__ import annotations

from mindunload.llm.client import OllamaClient


class Thinking(OllamaClient):
    """Speaks the two shapes a thinking model can answer in."""

    def __init__(self, thinking_answer: str = ""):
        self.calls: list[bool] = []
        self._thinking_answer = thinking_answer

    def _chat(self, messages, model, format=None, think=False, on_token=None, num_ctx=None):
        self.calls.append(think)
        if think:
            return self._thinking_answer, {"prompt_tokens": 10, "output_tokens": 90}
        return "Die Antwort", {"prompt_tokens": 10, "output_tokens": 20}


def test_an_empty_answer_after_thinking_is_asked_for_again():
    client = Thinking("")

    assert client.generate("briefing", "s", "u", "m", think=True) == "Die Antwort"
    assert client.calls == [True, False]


def test_an_answer_that_came_back_is_not_asked_twice():
    client = Thinking("Alles da")

    assert client.generate("briefing", "s", "u", "m", think=True) == "Alles da"
    assert client.calls == [True]


def test_without_thinking_nothing_is_retried():
    """think=False is the normal path: an empty answer there is a real problem
    and asking again would only cost the same wait twice."""
    client = Thinking("")

    client._chat = lambda messages, model, **options: (
        client.calls.append(options.get("think")) or ("", {"prompt_tokens": 1, "output_tokens": 0})
    )

    assert client.generate("briefing", "s", "u", "m") == ""
    assert client.calls == [False]
