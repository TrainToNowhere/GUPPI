import pytest

from guppi.db import engine as db_engine
from guppi.services import stream


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    # The data folder too: without it a test read the user's real vector index and embedding model (E165).
    from guppi.services import embeddings, vector_index

    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    vector_index.forget()
    embeddings.reset()
    db_engine.init_db(f"sqlite:///{tmp_path}/test.db")
    yield
    vector_index.forget()
    embeddings.reset()


@pytest.fixture(autouse=True)
def test_client_host(monkeypatch):
    """Starlette's test client sends `Host: testserver`; the guard only knows
    loopback names in production, so the tests widen the default set."""
    from guppi.web import guard

    monkeypatch.setattr(guard, "LOCAL_HOSTS", guard.LOCAL_HOSTS | {"testserver"})


@pytest.fixture(autouse=True)
def no_desktop_queries(monkeypatch):
    """No test talks to the user's desktop.

    The settings form asks the display server which monitors exist, and the
    meeting capture asks the portal for a picture. Both are real D-Bus calls
    that would answer with whatever the developer happens to have plugged in —
    slow, machine-dependent, and none of a test's business. A test that wants a
    layout sets one up itself.
    """
    from guppi.services import screens

    monkeypatch.setattr(screens, "monitors", lambda refresh=False: [])

    def no_picture(*args, **kwargs):
        raise screens.ScreenUnavailable("no screen in a test")

    # Not `take` itself: that is the composed path a test may want to walk.
    monkeypatch.setattr(screens, "capture", no_picture)
    # OCR loads an ONNX session (a second, and a few hundred megabytes of
    # models) that no test needs: what is read off a picture is checked against
    # a fixed text, and the picture itself against its geometry.
    monkeypatch.setattr(screens, "ocr", lambda png: ("", False))


@pytest.fixture(autouse=True)
def no_provider_catalogue(monkeypatch):
    """The statistics dashboard prices a cloud call with the provider's model
    catalogue. Fetching it would be a real network call in every test that
    opens the dashboard — slow and dependent on whether the machine happens to
    be online. The catalogue is empty instead, so the cost column says
    "price unknown" rather than inventing a number."""
    from guppi.llm import openrouter

    monkeypatch.setattr(openrouter, "refresh_models", lambda *a, **k: [])


@pytest.fixture(autouse=True)
def no_colibri_server(fresh_db):
    """colibri is off in a test: the settings form would otherwise ask
    127.0.0.1:8000 for its models — and on a machine where `coli serve` runs,
    the answer would depend on which model the developer started. A test that
    is about colibri switches it on itself (tests/test_colibri.py)."""
    from guppi.services import settings

    settings.set("colibri_base_url", "")


@pytest.fixture(autouse=True)
def no_npu(monkeypatch):
    """No test compiles a model on this machine's NPU (five minutes the first
    time). A test that is about the NPU fakes one itself (test_whisper_npu.py)."""
    from guppi.services import whisper_npu

    monkeypatch.setattr(whisper_npu, "_npu_present", lambda: False)
    whisper_npu.forget()


@pytest.fixture(autouse=True)
def clean_stream_buffers():
    """The live answer buffers are process-wide; a leftover from a test that
    stops mid-answer would show up as a running answer in the next one."""
    yield
    for capture_id in list(stream._buffers):
        stream.finish(capture_id)


CHUNK_SIZE = 8  # characters per streamed chunk in FakeLlmClient.generate


class FakeLlmClient:
    """Returns queued pydantic responses per feature; records every call."""

    def __init__(self, responses: dict[str, list]):
        self.responses = {k: list(v) for k, v in responses.items()}
        self.calls: list[tuple[str, str]] = []  # (feature, user message)
        self.thinking: dict[str, bool] = {}  # feature -> think flag it was called with

    def generate(self, feature, system, user, model, think=False, on_token=None):
        self.calls.append((feature, user))
        self.thinking[feature] = think
        response = self.responses[feature].pop(0)
        if on_token is not None:
            # Same contract as the real client: chunks out AND the full text
            # returned. Fixed-width slices, so the chunks join back exactly.
            for start in range(0, len(response), CHUNK_SIZE):
                on_token(response[start : start + CHUNK_SIZE])
        return response

    def structured(self, feature, system, user, schema, model):
        self.calls.append((feature, user))
        if feature not in self.responses or not self.responses[feature]:
            raise AssertionError(f"unexpected LLM call: {feature}")
        response = self.responses[feature].pop(0)
        if isinstance(response, Exception):
            raise response
        # A schema restricted at runtime (llm/schemas.parsed_items_schema) is a
        # subclass of the plain one; a test queues the plain one.
        assert isinstance(response, schema) or issubclass(schema, type(response)), (
            f"{feature}: wrong schema {type(response)}"
        )
        return response


@pytest.fixture(autouse=True)
def no_colibri_make(monkeypatch):
    """No test starts or stops the user's colibri (#1733): a job that finds no model would run `make colibri-start`
    for real. The calls are recorded instead, for the tests that look at them."""
    from guppi.llm import colibri_sleep

    calls: list[str] = []
    monkeypatch.setattr(colibri_sleep, "_make", lambda target, wait: calls.append(target))
    monkeypatch.setattr(colibri_sleep, "_last_wake", None)
    return calls
