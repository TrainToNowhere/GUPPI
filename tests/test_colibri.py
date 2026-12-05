"""A second local engine: colibri's `coli serve`, chosen per model with the prefix "colibri/".

Nothing here talks to a server: `requests` is replaced by a fake that answers like colibri's OpenAI-compatible
gateway does (docs/api.md of colibri: /v1/chat/completions, /v1/models, `enable_thinking`, usage counts, and
usage in a stream only with `stream_options.include_usage`).
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from guppi.db.engine import session
from guppi.db.models import InferenceLog
from guppi.llm import client as client_module
from guppi.llm import colibri
from guppi.llm import openrouter
from guppi.services import settings


class Answer(BaseModel):
    title: str


class FakeResponse:
    def __init__(self, body: dict | None = None, status: int = 200, lines: list[str] | None = None):
        self._body = body or {}
        self.status_code = status
        self.text = json.dumps(self._body)
        self._lines = lines or []

    def json(self):
        return self._body

    def iter_lines(self):
        for line in self._lines:
            yield line.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        pass


def completion(text: str) -> FakeResponse:
    """One answer, readable whole and as a stream — colibri's client streams every call (pp/s, tg/s)."""
    usage = {"prompt_tokens": 40, "completion_tokens": 160}
    return FakeResponse(
        {"choices": [{"message": {"content": text}}], "usage": usage},
        lines=[
            "data: " + json.dumps({"choices": [{"delta": {"content": text}}]}),
            "data: " + json.dumps({"choices": [], "usage": usage}),
            "data: [DONE]",
        ],
    )


@pytest.fixture
def posted(monkeypatch):
    calls: list[dict] = []
    state = {"response": completion("Hallo"), "raise": None}

    def fake_post(url, headers=None, json=None, timeout=None, stream=False):  # noqa: A002
        calls.append(dict(url=url, headers=headers, payload=json, stream=stream))
        if state["raise"] is not None:
            raise state["raise"]
        return state["response"]

    monkeypatch.setattr(openrouter.requests, "post", fake_post)
    return SimpleNamespace(calls=calls, state=state)


@pytest.fixture(autouse=True)
def colibri_on(no_colibri_server, monkeypatch):
    """Switched on at its default address (the shared fixtures switch it off),
    idle — never the real server that may run on this machine."""
    settings.set("colibri_base_url", colibri.DEFAULT_BASE_URL)
    monkeypatch.setattr(colibri, "_idle", lambda base: True)
    colibri.forget_grammar_support()


def _last_log() -> InferenceLog:
    with session() as s:
        return s.query(InferenceLog).order_by(InferenceLog.id.desc()).first()


# --- the prefix ------------------------------------------------------------


def test_only_a_prefixed_model_belongs_to_colibri():
    assert colibri.is_colibri("colibri/qwen36-35b")
    assert colibri.model_id("colibri/qwen36-35b") == "qwen36-35b"
    assert not colibri.is_colibri("qwen3.5:4b")
    assert not colibri.is_colibri("hf.co/bartowski/Qwen_Qwen3.6-35B-A3B-GGUF:Q4_K_M")


# --- the call --------------------------------------------------------------


def test_a_call_goes_to_the_configured_server_without_thinking(posted):
    settings.set("colibri_base_url", "http://127.0.0.1:8000/v1/")

    text = colibri.client().generate("ask", "Du bist knapp.", "Was ist zu tun?", "colibri/qwen36-35b")

    assert text == "Hallo"
    call = posted.calls[0]
    assert call["url"] == "http://127.0.0.1:8000/v1/chat/completions"
    assert call["payload"]["model"] == "qwen36-35b"  # the server's id, not GUPPI's prefixed name
    assert call["payload"]["enable_thinking"] is False
    assert call["payload"]["temperature"] == 0


def test_thinking_is_asked_for_only_when_the_caller_wants_it(posted):
    colibri.client().generate("review", "s", "u", "colibri/qwen36-35b", think=True)

    assert posted.calls[0]["payload"]["enable_thinking"] is True


def test_a_call_is_logged_under_its_prefixed_name_with_tokens_and_no_cost(posted):
    colibri.client().generate("ask", "s", "u", "colibri/qwen36-35b")

    row = _last_log()
    assert row.model == "colibri/qwen36-35b"
    assert (row.prompt_tokens, row.output_tokens) == (40, 160)
    assert row.cost_usd is None  # a local engine costs nothing measurable, and nothing is estimated


def test_a_structured_answer_sends_the_schema_and_is_validated(posted):
    posted.state["response"] = completion('{"title": "Zahnarzt"}')

    answer = colibri.client().structured("parse_items", "s", "u", Answer, "colibri/qwen36-35b")

    assert answer.title == "Zahnarzt"
    payload = posted.calls[0]["payload"]
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["enable_thinking"] is False


def test_a_stream_asks_for_the_usage_colibri_only_sends_on_request(posted):
    posted.state["response"] = FakeResponse(lines=[
        "data: " + json.dumps({"choices": [{"delta": {"content": "Hal"}}]}),
        "data: " + json.dumps({"choices": [{"delta": {"content": "lo"}}]}),
        "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 7}}),
        "data: [DONE]",
    ])
    pieces: list[str] = []

    text = colibri.client().generate("chat", "s", "u", "colibri/qwen36-35b", on_token=pieces.append)

    assert (text, pieces) == ("Hallo", ["Hal", "lo"])
    assert posted.calls[0]["payload"]["stream_options"] == {"include_usage": True}
    assert (_last_log().prompt_tokens, _last_log().output_tokens) == (5, 7)


def test_a_stream_the_server_closed_without_done_is_an_error_not_an_empty_answer(posted):
    """colibri closes a committed stream silently when its engine fails (its _fail, #597):
    no [DONE], no usage. That is no answer — not a blank one (capture 125, 2026-11-26)."""
    posted.state["response"] = FakeResponse(lines=[])

    with pytest.raises(openrouter.OpenRouterError, match="without \\[DONE\\]"):
        colibri.client().generate("ask_answer", "s", "u", "colibri/qwen36-35b")


def test_a_stream_cut_off_mid_answer_is_not_kept_as_a_shorter_answer(posted):
    posted.state["response"] = FakeResponse(lines=[
        "data: " + json.dumps({"choices": [{"delta": {"content": "Am 12.08. steht"}}]}),
    ])

    with pytest.raises(openrouter.OpenRouterError, match="without \\[DONE\\]"):
        colibri.client().generate("ask_answer", "s", "u", "colibri/qwen36-35b", on_token=lambda _: None)


def test_an_answer_the_window_cut_off_is_not_kept_as_a_whole_one(posted):
    """colibri ends a stream normally when the context is full — with [DONE] and
    finish_reason "length". A meeting page cut there would be saved as if whole."""
    posted.state["response"] = FakeResponse(lines=[
        "data: " + json.dumps({"choices": [{"delta": {"content": "## Budget\nDas Budget"}}]}),
        "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "length"}]}),
        "data: [DONE]",
    ])

    with pytest.raises(openrouter.OpenRouterError, match="cut off"):
        colibri.client().generate("meeting_notes", "s", "u", "colibri/qwen36-35b", on_token=lambda _: None)
    assert _last_log().feature == "meeting_notes"  # it ran and was paid for: still in the log


def test_an_answer_that_stopped_on_its_own_stands(posted):
    posted.state["response"] = FakeResponse(lines=[
        "data: " + json.dumps({"choices": [{"delta": {"content": "Fertig."}}]}),
        "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
        "data: [DONE]",
    ])

    assert colibri.client().generate("ask_answer", "s", "u", "colibri/qwen36-35b") == "Fertig."


def test_a_server_that_is_not_running_raises(posted):
    import requests

    posted.state["raise"] = requests.ConnectionError("refused")

    with pytest.raises(openrouter.OpenRouterError, match="ConnectionError"):
        colibri.client().generate("ask", "s", "u", "colibri/qwen36-35b")


# --- the routing -------------------------------------------------------------


def test_the_app_client_sends_every_model_to_colibri(posted):
    """Ollama is gone (E101): a prefixed name and a bare id both reach colibri, as the server's id."""
    routed = client_module.Routed()

    assert routed.generate("ask", "s", "u", "colibri/qwen36-35b") == "Hallo"
    assert routed.generate("ask", "s", "u", "qwen36-35b") == "Hallo"

    assert [call["payload"]["model"] for call in posted.calls] == ["qwen36-35b", "qwen36-35b"]


def test_a_colibri_that_is_not_there_fails_the_call_for_the_worker_to_wait(posted):
    """No other model answers instead — another model's answer would pass for the one the user chose; the
    worker keeps the capture waiting (worker.EngineWaiting)."""
    import requests

    posted.state["raise"] = requests.ConnectionError("refused")

    with pytest.raises(openrouter.EngineUnreachable):
        client_module.Routed().generate("ask", "s", "u", "colibri/qwen36-35b")


# --- the model list ------------------------------------------------------------


def test_the_server_s_models_are_offered_with_the_prefix(monkeypatch):
    def fake_get(url, timeout=None):
        assert url == "http://127.0.0.1:8000/v1/models"
        return FakeResponse({"object": "list", "data": [{"id": "qwen36-35b", "object": "model"}]})

    monkeypatch.setattr(colibri.requests, "get", fake_get)

    assert colibri.list_models() == ["colibri/qwen36-35b"]


def test_no_server_means_no_models_and_no_error(monkeypatch):
    import requests

    def refused(url, timeout=None):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(colibri.requests, "get", refused)

    assert colibri.list_models() == []


def test_the_server_s_window_is_read_from_its_model_list(monkeypatch):
    """qwen3-coder-30b was served with 16384 (2026-11-27) — half of what a meeting call may take."""
    body = {"data": [{"id": "qwen3-coder-30b-a3b-colibri", "context_length": 16384, "max_model_len": 16384}]}
    monkeypatch.setattr(colibri.requests, "get", lambda url, timeout=None: FakeResponse(body))

    assert colibri.served_context() == 16384


def test_a_server_that_names_no_window_or_does_not_answer_has_none(monkeypatch):
    import requests

    monkeypatch.setattr(colibri.requests, "get", lambda url, timeout=None: FakeResponse({"data": [{"id": "x"}]}))
    assert colibri.served_context() is None

    def refused(url, timeout=None):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(colibri.requests, "get", refused)
    assert colibri.served_context() is None


def test_an_empty_address_switches_colibri_off(monkeypatch):
    settings.set("colibri_base_url", "")

    def never(url, timeout=None):
        raise AssertionError("nothing may be asked")

    monkeypatch.setattr(colibri.requests, "get", never)

    assert colibri.list_models() == []


# --- the settings ---------------------------------------------------------------


def test_the_settings_offer_no_model_choice_and_name_the_loaded_one(monkeypatch):
    """A server holds one model, so there is nothing to choose (GUPPI entry 1406)."""
    from guppi.web import settings_schema

    monkeypatch.setattr(colibri, "list_models", lambda: ["colibri/qwen36-35b"])
    monkeypatch.setattr(settings_schema.voice, "list_input_devices", lambda: [])

    fields = {field["key"]: field for group in settings_schema.build()["groups"] for field in group["fields"]}

    assert not {"model_router", "model_standard", "model_quality"} & set(fields)
    assert "colibri/qwen36-35b" in fields["colibri_base_url"]["hint"]
    assert "ollama_base_url" not in fields


def test_with_no_model_set_the_loaded_one_is_used(monkeypatch):
    from guppi import pipeline

    monkeypatch.setattr(colibri, "list_models", lambda: ["colibri/qwen36-35b"])
    settings.set("model_standard", "")

    assert pipeline._model() == "colibri/qwen36-35b"
    assert pipeline._quality_model() == "colibri/qwen36-35b"


# --- an engine without grammars (qwen36, colibri 2026-11) -------------------

UNSUPPORTED = FakeResponse(
    {"error": {"message": "`response_format` grammars are not supported by the qwen36 engine yet.",
               "type": "invalid_request_error", "param": "response_format", "code": "unsupported_parameter"}},
    status=400,
)


@pytest.fixture
def answers(monkeypatch):
    """A queue of responses, one per request."""
    calls: list[dict] = []
    queue: list[FakeResponse] = []

    def fake_post(url, headers=None, json=None, timeout=None, stream=False):  # noqa: A002
        calls.append(json)
        return queue.pop(0)

    monkeypatch.setattr(openrouter.requests, "post", fake_post)
    colibri.forget_grammar_support()
    return SimpleNamespace(calls=calls, queue=queue)


def test_an_engine_without_grammars_is_asked_again_with_the_schema_in_the_prompt(answers):
    answers.queue += [UNSUPPORTED, completion('{"title": "Zahnarzt"}')]

    answer = colibri.client().structured("parse_items", "Du sortierst.", "u", Answer, "colibri/qwen3.6-colibri")

    assert answer.title == "Zahnarzt"
    first, second = answers.calls
    assert "response_format" in first and "response_format" not in second
    system = second["messages"][0]["content"]
    assert system.startswith("Du sortierst.") and '"title"' in system  # the schema, as text
    assert _last_log().model == "colibri/qwen3.6-colibri"


def test_the_refusal_is_remembered_per_model(answers):
    answers.queue += [UNSUPPORTED, completion('{"title": "a"}'), completion('{"title": "b"}')]

    colibri.client().structured("x", "s", "u", Answer, "colibri/qwen3.6-colibri")
    colibri.client().structured("x", "s", "u", Answer, "colibri/qwen3.6-colibri")

    assert ["response_format" in call for call in answers.calls] == [True, False, False]


def test_another_bad_request_is_not_mistaken_for_a_missing_grammar(answers):
    answers.queue += [FakeResponse({"error": {"message": "context_length_exceeded", "param": "messages"}}, status=400)]

    with pytest.raises(openrouter.OpenRouterError, match="400"):
        colibri.client().structured("x", "s", "u", Answer, "colibri/qwen3.6-colibri")
    assert len(answers.calls) == 1


def test_an_answer_in_a_code_fence_is_read_as_its_json(answers):
    answers.queue += [UNSUPPORTED, completion('```json\n{"title": "Zahnarzt"}\n```')]

    assert colibri.client().structured("x", "s", "u", Answer, "colibri/qwen3.6-colibri").title == "Zahnarzt"
    assert len(answers.calls) == 2  # no repair round for a fence


# --- quotes the model copies from the sentence (2026-11-26) -----------------
# Without a grammar qwen36 copies the user's quotes into a JSON string as they
# are: 'zeigt "Meeting-Aufnahme", was unpassend ist' broke the answer, and the
# repair round wrote it the same way — the capture failed three times.


class Note(BaseModel):
    title: str
    notes: str = ""


def test_quotes_copied_from_the_sentence_are_read_as_text(answers):
    raw = '{"title": "Hilfe-Box", "notes": "zeigt "Meeting-Aufnahme", was unpassend ist."}'
    answers.queue += [UNSUPPORTED, completion(raw)]

    answer = colibri.client().structured("x", "s", "u", Note, "colibri/qwen3.6-colibri")

    assert answer.notes == 'zeigt "Meeting-Aufnahme", was unpassend ist.'
    assert len(answers.calls) == 2  # no repair round needed


@pytest.mark.parametrize(
    "raw, notes",
    [
        ('{"title": "a", "notes": "Modus "Fragen" fehlt"}', 'Modus "Fragen" fehlt'),
        ('{"title": "a", "notes": "„Meeting-Aufnahme" passt nicht"}', '„Meeting-Aufnahme" passt nicht'),
        ('{"title": "a", "notes": "ein "Zitat"."}', 'ein "Zitat".'),
        ('{"title": "a",\n  "notes": "x "y"" }', 'x "y"'),
    ],
)
def test_inner_quotes_are_escaped(raw, notes):
    assert json.loads(colibri.repaired_quotes(raw))["notes"] == notes


def test_valid_json_is_left_exactly_as_it_is():
    raw = '{"title": "a", "notes": "schon \\"maskiert\\"", "tags": ["x", "y"], "n": 1}'
    assert colibri.repaired_quotes(raw) == raw


def test_what_cannot_be_repaired_is_left_for_the_repair_round():
    raw = '{"title": "a", "notes": }'
    assert colibri.repaired_quotes(raw) == raw


# --- an answer in the shape of the schema (2026-11-26, E83) -----------------
# Shown the schema, qwen36 answered {"description": …, "properties": {values}}.
# Pydantic ignored both keys and every field fell back to its default: the Ask
# path lost its keywords in 24 of 40 questions, silently.


class Query(BaseModel):
    keywords: list[str] = []
    about: str = "due"


def test_values_wrapped_in_the_schema_shape_are_read(answers):
    raw = ('{"description": "stage 1", "properties": {"keywords": ["Ersatzschlüssel"], "about": "due"},'
           ' "title": "AskQuery", "type": "object"}')
    answers.queue += [UNSUPPORTED, completion(raw)]

    answer = colibri.client().structured("ask_query", "s", "u", Query, "colibri/qwen3.6-colibri")

    assert answer.keywords == ["Ersatzschlüssel"]


def test_a_plain_answer_is_not_unwrapped():
    raw = '{"keywords": ["a"], "about": "created"}'
    assert colibri.unwrapped(raw) == raw


def test_an_object_with_other_keys_beside_properties_is_left_alone():
    raw = '{"keywords": ["a"], "properties": {"x": 1}}'
    assert colibri.unwrapped(raw) == raw


def test_the_schema_is_shown_as_a_description_of_the_values(answers):
    answers.queue += [UNSUPPORTED, completion('{"keywords": []}')]
    colibri.client().structured("ask_query", "s", "u", Query, "colibri/qwen3.6-colibri")
    system = answers.calls[1]["messages"][0]["content"]
    assert "not the schema" in system


def test_the_header_names_the_loaded_model_when_none_is_set(monkeypatch):
    """Since no model is chosen in the settings, the header asks the server (1406)."""
    from guppi.web import app

    monkeypatch.setattr(colibri, "list_models", lambda: ["colibri/qwen36-35b"])
    settings.set("model_standard", "")

    assert "colibri/qwen36-35b" in app._model_label()


# --- an object closed too early (2026-11-27) ---------------------------------
# qwen3-coder-30b closed the root after the list: '…]}, "changes_existing": false,
# "asks_question": false}'. The repair round wrote the same bytes again.


class Parsed(BaseModel):
    items: list[dict] = []
    changes_existing: bool = False
    asks_question: bool = True


def test_a_root_closed_too_early_is_reopened(answers):
    raw = ('{"items": [{"type": "APPOINTMENT", "title": "Termin mit Jonas"}]}, '
           '"changes_existing": false, "asks_question": false}')
    answers.queue += [UNSUPPORTED, completion(raw)]

    answer = colibri.client().structured("parse_items", "s", "u", Parsed, "colibri/qwen3-coder-30b-a3b-colibri")

    assert answer.items[0]["title"] == "Termin mit Jonas"
    assert answer.asks_question is False  # the keys after the early brace count
    assert len(answers.calls) == 2  # no repair round needed


@pytest.mark.parametrize(
    "raw",
    [
        '{"items": [], "asks_question": false}',  # valid: untouched
        '{"items": []} Ich hoffe, das hilft.',  # a sentence after it is not a key
        '{"items": [{"a": 1}]}, "x": }',  # reopened it still does not parse
        '{"a": 1}, {"b": 2}',  # a second object, not keys of the first
    ],
)
def test_only_an_early_brace_followed_by_keys_is_reopened(raw):
    assert colibri.reopened(raw) == raw


# --- a server that names no model yet (E138) ---------------------------------


def test_a_server_that_names_no_model_is_not_there_yet(monkeypatch):
    """Capture 154 (2026-12-01) failed for good with "model `unset` does not exist": colibri was still loading and
    listed no model, the client sent "unset", the 404 read as a real error. Not there yet means: wait."""
    from guppi.llm.openrouter import EngineUnreachable

    monkeypatch.setattr(colibri, "list_models", lambda: [])
    client = colibri.ColibriClient("http://127.0.0.1:8000/v1")
    with pytest.raises(EngineUnreachable):
        client.for_model("")


def test_an_empty_model_is_resolved_when_the_server_names_one(monkeypatch):
    monkeypatch.setattr(colibri, "list_models", lambda: ["colibri/qwen3-coder-30b-a3b-colibri"])
    client = colibri.ColibriClient("http://127.0.0.1:8000/v1")
    assert client.for_model("")._model == "qwen3-coder-30b-a3b-colibri"
