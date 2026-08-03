import pytest

from mindunload.db import engine as db_engine
from mindunload.services import stream


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db_engine.init_db(f"sqlite:///{tmp_path}/test.db")
    yield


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
        self.context: dict[str, int | None] = {}  # feature -> num_ctx it asked for

    def generate(self, feature, system, user, model, think=False, on_token=None, num_ctx=None):
        self.calls.append((feature, user))
        self.thinking[feature] = think
        self.context[feature] = num_ctx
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
        assert isinstance(response, schema), f"{feature}: wrong schema {type(response)}"
        return response
