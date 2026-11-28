"""A schema whose fields all have defaults validates any object — a wrong-shaped
answer then "succeeds" with nothing in it (E83: AskQuery lost its keywords in 24
of 40 questions). Those schemas refuse unknown keys, so the answer fails and the
client's repair round asks again."""

import pytest
from pydantic import ValidationError

from guppi.llm.schemas import AskQuery, meeting_meta_schema


@pytest.mark.parametrize(
    "raw",
    [
        '{"AskQuery": {"keywords": ["Zahnarzt"]}}',
        '{"keyword": ["Zahnarzt"]}',
        '{"answer": {"keywords": ["Zahnarzt"]}}',
    ],
)
def test_a_wrong_shaped_ask_query_fails_loudly(raw):
    with pytest.raises(ValidationError):
        AskQuery.model_validate_json(raw)


def test_a_right_ask_query_still_reads():
    assert AskQuery.model_validate_json('{"keywords": ["Zahnarzt"], "about": "due"}').keywords == ["Zahnarzt"]


def test_a_wrong_shaped_meeting_meta_fails_loudly():
    with pytest.raises(ValidationError):
        meeting_meta_schema(["Arbeit"]).model_validate_json('{"properties": {"category": "Arbeit"}}')


def test_a_right_meeting_meta_still_reads():
    meta = meeting_meta_schema(["Arbeit"]).model_validate_json('{"category": "Arbeit", "tags": ["a"]}')
    assert meta.category == "Arbeit"
