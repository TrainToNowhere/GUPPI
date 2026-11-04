"""The question prompt, and the way it broke.

`ask_query.txt` was rewritten wholesale to teach the app the difference between
"when is it due" and "when was it added" — nested bullets, the new field first,
examples. The prompt was clearer to read and useless to a 4B model: it answered
every question with `null` period and no keywords, the pipeline fell back to
"everything from the last days", and the chat answered every question with a
summary instead of an answer.

What works is the original instruction verbatim plus one short bullet. The
tests below keep that shape (fields named, JSON demanded) and — behind
MINDUNLOAD_LIVE_LLM=1 — check the thing that actually broke: what the model
resolves from a real question.
"""

from __future__ import annotations

import os
import pathlib

import pytest

from mindunload.llm import prompts

PROMPT_FILE = pathlib.Path(__file__).resolve().parent.parent / "mindunload" / "prompts" / "ask_query.txt"


def test_the_prompt_asks_for_all_three_fields():
    """A rewrite that drops one of them silently breaks the query."""
    text = PROMPT_FILE.read_text()

    for field in ("period_start", "period_end", "keywords", "about", "categories", "tags"):
        assert field in text, f"{field} is no longer asked for"


def test_the_prompt_still_demands_json():
    assert "JSON only" in PROMPT_FILE.read_text()


def test_the_prompt_is_short():
    """A long prompt with nested bullets is what made the small model answer
    nothing at all — the instruction has to stay a handful of lines."""
    lines = [line for line in PROMPT_FILE.read_text().splitlines() if line.strip()]

    assert len(lines) <= 15


def test_it_loads_without_the_language_rule():
    """The query resolution is a classification, not user-facing text."""
    text = prompts.load("ask_query", with_language_rule=False)

    assert "about" in text
    assert "MUST be written in" not in text  # no language rule appended


# --- what the model actually resolves -------------------------------------

LIVE = os.environ.get("MINDUNLOAD_LIVE_LLM") == "1"


def _live_model() -> str | None:
    """The configured model, if Ollama is up and has it."""
    from mindunload.services import ollama_check, settings

    base_url = settings.get("ollama_base_url") or "http://localhost:11434"
    model = settings.get("model_standard") or settings.DEFAULT_MODEL
    return model if model in ollama_check.list_models(base_url) else None


@pytest.mark.skipif(not LIVE, reason="set MINDUNLOAD_LIVE_LLM=1 to ask a real model")
def test_a_real_model_still_resolves_questions():
    """The regression this file exists for: every question came back empty."""
    from datetime import datetime

    from mindunload.llm.client import default_client
    from mindunload.llm.schemas import AskQuery

    model = _live_model()
    if model is None:
        pytest.skip("the configured model is not pulled")

    client = default_client()
    now = datetime.now()

    def resolve(question: str) -> AskQuery:
        return client.structured(
            "ask_query",
            prompts.load("ask_query", with_language_rule=False),
            f"{prompts.current_date_line(now)}\nInput: {question}",
            AskQuery,
            model,
        )

    tomorrow = resolve("Was steht morgen an?")
    assert tomorrow.period_start is not None, "a question with a day resolves to no period"
    assert tomorrow.about == "due"

    topic = resolve("Was ist mit dem Angebot für Stadtwerke?")
    assert topic.keywords, "a topic question resolves to no keywords"

    captured = resolve("Was habe ich heute erfasst?")
    assert captured.about == "created", "a question about additions is read as a schedule one"

    area = resolve("Was ist in der Kategorie Arbeit offen?")
    assert area.categories, "a question about a category resolves to none"

    tagged = resolve("Was habe ich mit kunde getaggt?")
    assert tagged.tags, "a question about a tag resolves to none"
