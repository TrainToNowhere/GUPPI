"""The one way out of the machine, and the three locks on it.

Nothing here talks to the internet: `requests.post` is replaced by a fake that
answers like the API does. What is tested is what the app promises — that
nothing leaves this computer unless switch, key and length all say so, that the
answer is validated like any local answer, and that a failed call falls back to
the local model instead of losing the capture.
"""

from __future__ import annotations

import json

import pytest
from pydantic import BaseModel

from guppi.llm import client as client_module
from guppi.llm import openrouter
from guppi.services import settings


class Answer(BaseModel):
    title: str
    tags: list[str]


class FakeResponse:
    def __init__(self, body: dict | None = None, status: int = 200, text: str = ""):
        self._body = body
        self.status_code = status
        self.text = text or json.dumps(body or {})

    def json(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        pass


def completion(text: str, prompt_tokens: int = 12, output_tokens: int = 34) -> FakeResponse:
    return FakeResponse(
        {
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": output_tokens},
        }
    )


class Calls:
    """The requests that went out, plus what the next one should answer.

    A wrapper over the list the fake keeps appending to, not a copy of it.
    """

    def __init__(self, calls: list, state: dict):
        self._calls = calls
        self.state = state

    def __len__(self) -> int:
        return len(self._calls)

    def __getitem__(self, index):
        return self._calls[index]

    def __iter__(self):
        return iter(self._calls)

    def __eq__(self, other) -> bool:
        return list(self._calls) == other

    def __repr__(self) -> str:
        return f"Calls({self._calls!r})"


class StreamResponse(FakeResponse):
    """What a streamed answer looks like: one JSON per line, then the terminator."""

    def __init__(self, pieces: list[str], usage: dict | None = None):
        super().__init__({})
        self._lines = [
            "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]})
            for piece in pieces
        ]
        self._lines.append(
            "data: "
            + json.dumps({"choices": [{"delta": {}}], "usage": usage or {"prompt_tokens": 5, "completion_tokens": 7}})
        )
        self._lines.append("data: " + "\x5bDONE\x5d")

    def iter_lines(self):
        for line in self._lines:
            yield line.encode("utf-8")


@pytest.fixture
def posted(monkeypatch):
    """Every request that would have gone out, and what to answer."""
    calls: list[dict] = []
    state = {"response": completion("Hallo"), "raise": None}

    def fake_post(url, headers=None, json=None, timeout=None, stream=False):  # noqa: A002
        calls.append(dict(url=url, headers=headers, payload=json, stream=stream))
        if state["raise"] is not None:
            raise state["raise"]
        return state["response"]

    monkeypatch.setattr(openrouter.requests, "post", fake_post)
    return Calls(calls, state)


def configure(on: str = "1", key: str = "sk-or-test", model: str = "qwen/qwen3-32b", minimum: str = "100"):
    settings.set("openrouter_enabled", on)
    settings.set("openrouter_api_key", key)
    settings.set("openrouter_model", model)
    settings.set("openrouter_min_chars", minimum)


# --- the three locks ------------------------------------------------------


def test_off_by_default():
    assert openrouter.client_if_wanted("x" * 10**6) is None


def test_a_stored_key_alone_sends_nothing():
    """The switch is the point: a key in the settings is not consent."""
    configure(on="0")

    assert openrouter.client_if_wanted("x" * 10**6) is None


def test_a_switched_on_door_without_a_key_stays_shut():
    configure(key="")

    assert openrouter.client_if_wanted("x" * 10**6) is None


def test_a_switched_on_door_without_a_model_stays_shut():
    configure(model="   ")

    assert openrouter.client_if_wanted("x" * 10**6) is None


def test_a_short_input_never_leaves_the_house():
    """However the switch stands: a normal capture is not a cloud job."""
    configure(minimum="20000")

    assert openrouter.client_if_wanted("Bitte Milch kaufen" * 100) is None


def test_a_long_input_opens_it():
    configure()

    client = openrouter.client_if_wanted("x" * 5000)

    assert client is not None


# --- the call itself -----------------------------------------------------


def test_an_answer_is_asked_for_and_returned(posted):
    client = openrouter.OpenRouterClient("sk-or-test", "qwen/qwen3-32b")

    text = client.generate("ask", "Du bist knapp.", "Was ist zu tun?", "qwen3.5:4b")

    assert text == "Hallo"
    assert len(posted) == 1
    call = posted[0]
    assert call["url"] == openrouter.BASE_URL
    assert call["headers"]["Authorization"] == "Bearer sk-or-test"
    assert call["payload"]["model"] == "qwen/qwen3-32b"  # not the local name
    assert call["payload"]["temperature"] == 0
    assert [m["role"] for m in call["payload"]["messages"]] == ["system", "user"]


def test_a_failing_call_raises_so_the_caller_can_fall_back(posted):
    posted.state["response"] = FakeResponse({"error": "no credit"}, status=402, text="no credit")

    client = openrouter.OpenRouterClient("sk-or-test", "m")
    with pytest.raises(openrouter.OpenRouterError, match="402"):
        client.generate("ask", "s", "u", "local")


def test_a_missing_network_raises_the_same_way(posted):
    import requests

    posted.state["raise"] = requests.ConnectionError("kein Netz")

    client = openrouter.OpenRouterClient("k", "m")
    with pytest.raises(openrouter.OpenRouterError, match="ConnectionError"):
        client.generate("ask", "s", "u", "local")


def test_the_provider_is_visible_in_the_inference_log(posted):
    """So the dashboard can say how much of the work left the house."""
    client = openrouter.OpenRouterClient("k", "qwen/qwen3-32b")

    assert client.label() == "openrouter/qwen/qwen3-32b"


def test_a_schema_answer_is_validated_and_repaired_once(posted):
    posted.state["response"] = completion("kein JSON")

    client = openrouter.OpenRouterClient("k", "m")
    with pytest.raises(client_module.SchemaValidationFailed):
        client.structured("wiki", "s", "u", Answer, "local")

    assert len(posted) == 2  # the repair round asked again
    assert "failed validation" in posted[1]["payload"]["messages"][-1]["content"]


def test_a_valid_schema_answer_comes_back_as_an_object(posted):
    posted.state["response"] = completion('{"title": "Zahnarzt", "tags": ["Gesundheit"]}')

    client = openrouter.OpenRouterClient("k", "m")
    answer = client.structured("wiki", "s", "u", Answer, "local")

    assert answer.title == "Zahnarzt"
    assert posted[0]["payload"]["response_format"]["type"] == "json_schema"


# --- routing between the two ---------------------------------------------


class Local:
    """A local client that says who answered and counts its calls."""

    def __init__(self, error: Exception | None = None):
        self.calls = 0
        self.error = error

    def generate(self, feature, system, user, model, think=False, on_token=None):
        self.calls += 1
        if self.error is not None:
            raise self.error
        if on_token is not None:
            on_token("lokal")
        return "lokal"

    def structured(self, feature, system, user, schema, model):
        self.calls += 1
        return schema(title="lokal", tags=[])


def test_a_short_input_goes_to_the_local_model(posted):
    configure()
    local = Local()

    text = client_module.Routed(local).generate("ask", "s", "kurz", "qwen3.5:4b")

    assert text == "lokal"
    assert local.calls == 1
    assert posted == []


def test_a_long_input_goes_out_when_the_door_is_open(posted):
    configure()
    local = Local()

    text = client_module.Routed(local).generate("wiki", "s", "x" * 5000, "qwen3.5:4b")

    assert text == "Hallo"
    assert local.calls == 0
    assert len(posted) == 1


def test_a_broken_call_falls_back_to_the_local_model(posted):
    """A capture that met a dead network must not be lost — just slower."""
    configure()
    posted.state["raise"] = RuntimeError("kein Netz")
    local = Local()

    text = client_module.Routed(local).generate("wiki", "s", "x" * 5000, "qwen3.5:4b")

    assert text == "lokal"
    assert local.calls == 1


def test_the_fallback_is_logged_rather_than_silent(posted, caplog):
    configure()
    posted.state["raise"] = RuntimeError("kein Netz")

    with caplog.at_level("WARNING"):
        client_module.Routed(Local()).generate("wiki", "s", "x" * 5000, "m")

    assert any("OpenRouter failed" in record.message for record in caplog.records)


def test_a_schema_answer_is_routed_the_same_way(posted):
    configure()
    posted.state["response"] = completion('{"title": "Cloud", "tags": []}')
    local = Local()

    answer = client_module.Routed(local).structured("wiki", "s", "x" * 5000, Answer, "m")

    assert answer.title == "Cloud"
    assert local.calls == 0


def test_the_stream_reaches_the_caller_from_the_cloud_too(posted):
    """The chat shows tokens as they arrive, local or not."""
    configure()
    posted.state["response"] = StreamResponse(["Hallo ", "Welt"])
    seen: list[str] = []

    text = client_module.Routed(Local()).generate(
        "ask", "s", "x" * 5000, "m", on_token=seen.append
    )

    assert seen == ["Hallo ", "Welt"]
    assert text == "Hallo Welt"
    assert posted[0]["stream"] is True


def test_the_same_bytes_are_sent_that_the_local_model_would_have_got(posted):
    """The prompt is the prompt: no extra context is smuggled out."""
    configure()
    local = Local()
    system, user = "SYSTEM-TEXT", "x" * 5000 + "ENDE"

    client_module.Routed(local).generate("wiki", system, user, "m")

    sent = posted[0]["payload"]["messages"]
    assert sent[0]["content"] == system
    assert sent[1]["content"] == user


def test_the_whole_prompt_decides_not_just_the_question(posted):
    """A short question with a long meeting transcript in its system prompt is
    a long input — that is where the local model crawls."""
    configure(minimum="2000")

    client_module.Routed(Local()).generate("ask", "T" * 5000, "Und?", "m")

    assert len(posted) == 1


# --- a failed cloud call must not look like a slow local one --------------


def test_the_reason_reaches_the_app(posted):
    """The bug this came from: a wrong model id made every long input fall back
    to the local model in silence — it just looked slow."""
    configure()
    posted.state["response"] = FakeResponse(
        {"error": {"message": "depseek/x is not a valid model ID"}}, status=400, text="not a valid model ID"
    )
    reasons: list[str] = []
    client = client_module.Routed(Local())
    client.on_remote_error = reasons.append

    client.generate("wiki", "s", "x" * 5000, "m")

    assert len(reasons) == 1
    assert "not a valid model ID" in reasons[0]


def test_eighteen_parts_of_a_map_reduce_report_one_problem(posted):
    configure()
    posted.state["raise"] = RuntimeError("kein Netz")
    reasons: list[str] = []
    client = client_module.Routed(Local())
    client.on_remote_error = reasons.append

    for _ in range(18):
        client.generate("wiki", "s", "x" * 5000, "m")

    assert len(reasons) == 1


def test_a_working_cloud_silences_nothing_afterwards(posted):
    """After a success the same reason is worth reporting again."""
    configure()
    reasons: list[str] = []
    client = client_module.Routed(Local())
    client.on_remote_error = reasons.append

    posted.state["raise"] = RuntimeError("kein Netz")
    client.generate("wiki", "s", "x" * 5000, "m")
    posted.state["raise"] = None
    client.generate("wiki", "s", "x" * 5000, "m")
    posted.state["raise"] = RuntimeError("kein Netz")
    client.generate("wiki", "s", "x" * 5000, "m")

    assert len(reasons) == 2


def test_a_broken_callback_does_not_break_the_answer(posted):
    configure()
    posted.state["raise"] = RuntimeError("kein Netz")
    client = client_module.Routed(Local())
    client.on_remote_error = lambda reason: (_ for _ in ()).throw(RuntimeError("UI kaputt"))

    assert client.generate("wiki", "s", "x" * 5000, "m") == "lokal"


# --- the typo advisor -----------------------------------------------------


def test_a_typo_is_recognised(monkeypatch):
    monkeypatch.setattr(
        openrouter, "known_models", lambda: ["deepseek/deepseek-v4.1-flash-1017", "qwen/qwen3-32b"]
    )

    assert openrouter.suggest_model("depseek/deepseek-v4.1-flash-1017") == (
        "deepseek/deepseek-v4.1-flash-1017"
    )


def test_a_valid_id_needs_no_advice(monkeypatch):
    monkeypatch.setattr(openrouter, "known_models", lambda: ["qwen/qwen3-32b"])

    assert openrouter.suggest_model("qwen/qwen3-32b") is None


def test_invented_ids_get_no_wild_guess(monkeypatch):
    monkeypatch.setattr(openrouter, "known_models", lambda: ["qwen/qwen3-32b"])

    assert openrouter.suggest_model("irgendwas/voellig-anderes") is None


def test_an_explicit_feature_model_needs_only_a_key():
    settings.set("openrouter_api_key", "")
    assert openrouter.client_for_model("qwen/qwen3-32b") is None

    settings.set("openrouter_api_key", "sk-or-test")
    assert openrouter.client_for_model("") is None
    client = openrouter.client_for_model("qwen/qwen3-32b")
    assert isinstance(client, openrouter.OpenRouterClient)


def test_offline_there_is_simply_no_advice(monkeypatch):
    monkeypatch.setattr(openrouter, "known_models", lambda: [])

    assert openrouter.suggest_model("depseek/x") is None


# --- the model picker -----------------------------------------------------

PROVIDERS = ("anthropic", "openai", "google", "deepseek", "meta", "minimax", "moonshotai", "qwen")


def _entry(model_id: str, created: int, prompt: str = "0.000001", completion: str = "0.000002"):
    provider = model_id.split("/", 1)[0]
    return {
        "id": model_id,
        "name": f"{provider.title()}: Modell {created}",
        "created": created,
        "pricing": {"prompt": prompt, "completion": completion},
    }


def test_the_picker_takes_the_five_newest_models_per_provider():
    entries = []
    for provider in PROVIDERS:
        entries += [_entry(f"{provider}/model-{index}", index) for index in range(8)]
    # Meta also publishes under meta-llama.
    entries.append(_entry("meta-llama/llama-new", 99))

    picked = openrouter.newest_models(entries)

    per_provider: dict[str, list[openrouter.ModelInfo]] = {}
    for model in picked:
        per_provider.setdefault(model.provider, []).append(model)
    assert set(per_provider) == {
        "Anthropic", "OpenAI", "Google", "DeepSeek", "Meta", "MiniMax", "MoonshotAI", "Qwen"
    }
    assert all(len(models) == 5 for models in per_provider.values())
    # Newest first inside each provider.
    for models in per_provider.values():
        assert [m.created for m in models] == sorted(
            [m.created for m in models], reverse=True
        )
    # The newest meta-llama model is part of Meta's five.
    assert "meta-llama/llama-new" in [m.id for m in per_provider["Meta"]]


def test_batch_and_free_variants_do_not_push_models_out_of_the_picker():
    entries = [
        _entry("anthropic/claude-real", 50),
        _entry("anthropic/claude-real:batch", 60),
        _entry("anthropic/claude-real:free", 70),
        _entry("anthropic/claude-other", 40),
    ]

    picked = openrouter.newest_models(entries, per_provider=2)

    assert [model.id for model in picked] == [
        "anthropic/claude-real",
        "anthropic/claude-other",
    ]


def test_prices_are_shown_per_million_tokens():
    model = openrouter.newest_models(
        [_entry("qwen/qwen-test", 1, prompt="0.00000015", completion="0.0000012")]
    )[0]

    assert model.prompt_cost == pytest.approx(0.15)
    assert model.completion_cost == pytest.approx(1.2)
    assert openrouter.format_cost(model.prompt_cost) == "$0.15"
    assert openrouter.format_cost(model.completion_cost) == "$1.20"


def test_an_unknown_price_is_not_invented():
    model = openrouter.newest_models(
        [{"id": "qwen/ohne-preis", "name": "Qwen: Test", "created": 1}]
    )[0]

    assert model.prompt_cost is None
    assert openrouter.format_cost(None) == "?"


# --- exact cost per call ----------------------------------------------------


def _last_log():
    from guppi.db.engine import session
    from guppi.db.models import InferenceLog

    with session() as s:
        return s.query(InferenceLog).order_by(InferenceLog.id.desc()).first()


def _usage(cost) -> FakeResponse:
    body = {
        "choices": [{"message": {"content": "hi"}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 2},
    }
    if cost is not ...:
        body["usage"]["cost"] = cost
    return FakeResponse(body)


def test_openrouter_cost_is_logged(posted):
    posted.state["response"] = _usage(0.0042)

    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", model="ignored")

    assert _last_log().cost_usd == pytest.approx(0.0042)


def test_a_streamed_call_logs_the_cost_of_the_usage_event(posted):
    posted.state["response"] = StreamResponse(
        ["a", "b"], usage={"prompt_tokens": 5, "completion_tokens": 7, "cost": 0.0123}
    )

    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", "local", on_token=lambda _: None)

    assert _last_log().cost_usd == pytest.approx(0.0123)


def test_a_missing_cost_is_none_not_zero(posted):
    posted.state["response"] = _usage(...)

    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", model="ignored")

    assert _last_log().cost_usd is None


def test_a_non_numeric_cost_is_none(posted):
    posted.state["response"] = _usage("free")

    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", model="ignored")

    assert _last_log().cost_usd is None


def test_structured_logs_the_cost(posted):
    posted.state["response"] = FakeResponse(
        {
            "choices": [{"message": {"content": '{"title": "Z", "tags": []}'}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "cost": 0.5},
        }
    )

    openrouter.OpenRouterClient("k", "m").structured("wiki", "s", "u", Answer, "local")

    assert _last_log().cost_usd == pytest.approx(0.5)


def test_structured_repair_round_adds_up_the_cost(posted):
    posted.state["response"] = _usage(0.25)
    posted.state["response"]._body["choices"][0]["message"]["content"] = "no json"

    with pytest.raises(client_module.SchemaValidationFailed):
        openrouter.OpenRouterClient("k", "m").structured("wiki", "s", "u", Answer, "local")

    assert _last_log().cost_usd == pytest.approx(0.5)


def test_a_local_log_has_no_cost():
    client_module.log_inference("chat", "colibri/qwen36-35b", 10, 1, 2)

    assert _last_log().cost_usd is None


def test_no_deprecated_usage_flags_are_sent(posted):
    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", model="ignored")
    posted.state["response"] = StreamResponse(["a"])
    openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", "l", on_token=lambda _: None)

    for call in posted:
        assert "usage" not in call["payload"]
        assert "stream_options" not in call["payload"]


def _bad_json(cost) -> FakeResponse:
    response = _usage(cost)
    response._body["choices"][0]["message"]["content"] = "no json"
    return response


def test_a_repair_round_without_cost_makes_the_sum_unknown(monkeypatch):
    answers = iter([_bad_json(0.25), _bad_json(...)])
    monkeypatch.setattr(openrouter.requests, "post", lambda *a, **k: next(answers))

    with pytest.raises(client_module.SchemaValidationFailed):
        openrouter.OpenRouterClient("k", "m").structured("wiki", "s", "u", Answer, "local")

    assert _last_log().cost_usd is None


def test_a_first_round_without_cost_makes_the_sum_unknown(monkeypatch):
    answers = iter([_bad_json(...), _bad_json(0.25)])
    monkeypatch.setattr(openrouter.requests, "post", lambda *a, **k: next(answers))

    with pytest.raises(client_module.SchemaValidationFailed):
        openrouter.OpenRouterClient("k", "m").structured("wiki", "s", "u", Answer, "local")

    assert _last_log().cost_usd is None


def test_the_first_round_is_logged_when_the_repair_call_fails(monkeypatch):
    answers = iter([_bad_json(0.25), openrouter.OpenRouterError("HTTP 500")])

    def fake_post(*args, **kwargs):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(openrouter.requests, "post", fake_post)

    with pytest.raises(openrouter.OpenRouterError):
        openrouter.OpenRouterClient("k", "m").structured("wiki", "s", "u", Answer, "local")

    log = _last_log()
    assert log.cost_usd == pytest.approx(0.25)
    assert log.validation_retries == 1


class BrokenStream(StreamResponse):
    def __init__(self, usage: dict | None, fail_after: int):
        super().__init__(["a", "b", "c"], usage=usage)
        self._fail_after = fail_after

    def iter_lines(self):
        for number, line in enumerate(super().iter_lines()):
            if number == self._fail_after:
                raise ConnectionError("stream cut")
            yield line


def test_a_stream_that_breaks_after_starting_is_logged(posted):
    posted.state["response"] = BrokenStream({"prompt_tokens": 5, "completion_tokens": 7}, fail_after=2)
    before = _last_log()

    with pytest.raises(ConnectionError):
        openrouter.OpenRouterClient("k", "m").generate("chat", "s", "x", "local", on_token=lambda _: None)

    log = _last_log()
    assert log is not None and (before is None or log.id != before.id)
    assert log.model == "openrouter/m"
    assert log.cost_usd is None  # the usage event never arrived


# --- a cap where an answer has no business running long (E126) -------------


def test_an_ask_answer_carries_a_token_cap(posted):
    client = openrouter.OpenRouterClient("k", "m")

    client.generate("ask_answer", "s", "u", "local")
    client.generate("research", "s", "u", "local")

    assert posted[0]["payload"]["max_tokens"] == openrouter.MAX_TOKENS["ask_answer"]
    assert "max_tokens" not in posted[1]["payload"]  # a meeting page or research may run long


def test_the_cap_holds_when_the_answer_streams(posted):
    posted.state["response"] = StreamResponse(["Hal", "lo"])
    client = openrouter.OpenRouterClient("k", "m")

    client.generate("ask_answer", "s", "u", "local", on_token=lambda chunk: None)

    assert posted[0]["payload"]["max_tokens"] == openrouter.MAX_TOKENS["ask_answer"]


def test_the_cap_is_far_above_every_real_answer():
    # Real colibri Ask answers 2026-11-24 … 12-01: at most 1,044 tokens; a runaway in the E125 bench passed 10,000.
    assert 2 * 1044 <= openrouter.MAX_TOKENS["ask_answer"] < 10000
