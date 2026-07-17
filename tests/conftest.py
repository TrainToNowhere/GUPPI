import pytest

from workplanner.db import engine as db_engine


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db_engine.init_db(f"sqlite:///{tmp_path}/test.db")
    yield


class FakeLlmClient:
    """Returns queued pydantic responses per feature; records every call."""

    def __init__(self, responses: dict[str, list]):
        self.responses = {k: list(v) for k, v in responses.items()}
        self.calls: list[tuple[str, str]] = []  # (feature, user message)
        self.thinking: dict[str, bool] = {}  # feature -> think flag it was called with

    def generate(self, feature, system, user, model, think=False):
        self.calls.append((feature, user))
        self.thinking[feature] = think
        return self.responses[feature].pop(0)

    def structured(self, feature, system, user, schema, model):
        self.calls.append((feature, user))
        if feature not in self.responses or not self.responses[feature]:
            raise AssertionError(f"unexpected LLM call: {feature}")
        response = self.responses[feature].pop(0)
        if isinstance(response, Exception):
            raise response
        assert isinstance(response, schema), f"{feature}: wrong schema {type(response)}"
        return response
