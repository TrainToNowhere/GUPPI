"""The phone's speech, pictures and embeddings through OpenRouter (task 1636). Nothing here goes out: requests.post
is replaced."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta

import numpy as np
import pytest
import requests

from guppi import device
from guppi.llm import cloud_media
from guppi.llm.openrouter import EngineUnreachable, OpenRouterError
from guppi.services import embeddings, settings, vector_index

from fake_embedder import FakeEmbedder


class Answer:
    def __init__(self, body: dict, status: int = 200):
        self.body, self.status_code, self.text = body, status, str(body)

    def json(self):
        return self.body


@pytest.fixture
def posted(monkeypatch):
    calls: list[dict] = []
    answers: list = []

    def fake_post(url, json=None, timeout=None, headers=None):  # noqa: A002
        calls.append({"url": url, "payload": json, "headers": headers, "timeout": timeout})
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(cloud_media.requests, "post", fake_post)
    settings.set("openrouter_api_key", "sk-or-test")
    settings.set("openrouter_model", "minimax/minimax-m3.1-flash")
    return calls, answers


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    vector_index.forget()
    yield tmp_path
    vector_index.forget()


@pytest.fixture
def android(monkeypatch):
    monkeypatch.setattr(device, "on_android", lambda: True)


def test_a_recording_goes_out_as_base64_with_its_format_and_language(posted, tmp_path):
    calls, answers = posted
    answers.append(Answer({"text": " Milch kaufen ", "usage": {"seconds": 4.2, "cost": 0.0001}}))
    recording = tmp_path / "rec.webm"
    recording.write_bytes(b"opus")

    assert cloud_media.transcribe(str(recording), "de") == ("Milch kaufen", 4.2)

    call = calls[0]
    assert call["url"] == "https://openrouter.ai/api/v1/audio/transcriptions"
    assert call["headers"]["Authorization"] == "Bearer sk-or-test"
    assert call["payload"] == {"model": "openai/whisper-large-v3-turbo", "language": "de",
                               "input_audio": {"data": base64.b64encode(b"opus").decode(), "format": "webm"}}


def test_the_speech_model_is_a_setting_and_auto_sends_no_language(posted, tmp_path):
    calls, answers = posted
    answers.append(Answer({"text": "Hallo"}))
    settings.set("openrouter_stt_model", "qwen/qwen3-asr-0.6b")
    recording = tmp_path / "rec.ogg"
    recording.write_bytes(b"x")

    assert cloud_media.transcribe(str(recording), "auto") == ("Hallo", 0.0)
    assert calls[0]["payload"]["model"] == "qwen/qwen3-asr-0.6b" and "language" not in calls[0]["payload"]


def test_an_unknown_audio_format_is_not_sent(posted, tmp_path):
    calls, _ = posted
    with pytest.raises(OpenRouterError):
        cloud_media.transcribe(str(tmp_path / "rec.xyz"), "de")
    assert calls == []


def test_without_a_key_nothing_goes_out(posted, tmp_path):
    calls, _ = posted
    settings.set("openrouter_api_key", "")
    recording = tmp_path / "rec.wav"
    recording.write_bytes(b"x")
    with pytest.raises(OpenRouterError, match="no API key"):
        cloud_media.transcribe(str(recording), "de")
    assert calls == []


def test_no_network_is_an_engine_that_cannot_be_reached(posted, tmp_path):
    _, answers = posted
    answers.append(requests.ConnectionError("offline"))
    recording = tmp_path / "rec.wav"
    recording.write_bytes(b"x")
    with pytest.raises(EngineUnreachable):
        cloud_media.transcribe(str(recording), "de")


def test_a_picture_is_read_by_the_chosen_chat_model(posted):
    calls, answers = posted
    answers.append(Answer({"choices": [{"message": {"content": "Rechnung\nSumme 12,40 €\n"}}], "usage": {}}))
    png = b"\x89PNG\r\n\x1a\nrest"

    assert cloud_media.read_image(png) == "Rechnung\nSumme 12,40 €"

    payload = calls[0]["payload"]
    assert calls[0]["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert payload["model"] == "minimax/minimax-m3.1-flash"
    image = payload["messages"][0]["content"][1]["image_url"]["url"]
    assert image == "data:image/png;base64," + base64.b64encode(png).decode()


def test_something_that_is_no_picture_is_not_sent(posted):
    calls, _ = posted
    with pytest.raises(OpenRouterError):
        cloud_media.read_image(b"%PDF-1.7")
    assert calls == []


def test_the_phone_reads_a_picture_in_the_cloud_and_not_with_rapidocr(android, monkeypatch):
    from guppi.services import screens

    monkeypatch.setattr(cloud_media, "read_image", lambda data: "Hallo")
    monkeypatch.setattr(screens, "ocr", lambda png: pytest.fail("asked the local OCR"))

    shot = screens.snapshot_of(b"\xff\xd8jpeg")
    assert (shot.text, shot.degraded) == ("Hallo", False)


def test_vectors_come_back_in_input_order_and_normalised(posted):
    calls, answers = posted
    answers.append(Answer({"data": [{"index": 1, "embedding": [0, 2]}, {"index": 0, "embedding": [3, 4]}]}))

    vectors = cloud_media.CloudEmbedder().embed(["a", "b"])

    assert calls[0]["payload"] == {"model": "qwen/qwen3-embedding-4b", "input": ["a", "b"]}
    assert np.allclose(vectors, [[0.6, 0.8], [0, 1]])


def test_long_lists_go_in_batches(posted):
    calls, answers = posted
    embedder = cloud_media.CloudEmbedder()
    embedder.batch = 2
    answers.extend(Answer({"data": [{"index": i, "embedding": [1, 0]} for i in range(n)]}) for n in (2, 1))

    assert embedder.embed(["a", "b", "c"]).shape == (3, 2)
    assert [call["payload"]["input"] for call in calls] == [["a", "b"], ["c"]]


def test_a_missing_vector_is_an_error_not_a_shifted_index(posted):
    _, answers = posted
    answers.append(Answer({"data": [{"index": 0, "embedding": [1, 0]}]}))
    with pytest.raises(OpenRouterError):
        cloud_media.CloudEmbedder().embed(["a", "b"])


def test_the_phone_embeds_in_the_cloud_only_with_a_key(android):
    assert embeddings.get() is None
    settings.set("openrouter_api_key", "sk-or-test")
    assert isinstance(embeddings.get(), cloud_media.CloudEmbedder)


def test_the_desktop_embeds_everything():
    assert embeddings.since() is None


def test_the_phone_remembers_when_it_began(android):
    first = embeddings.since()
    assert embeddings.since() == first
    assert settings.get(embeddings.SINCE_KEY) == first.isoformat()


def test_on_the_phone_only_entries_made_since_then_go_to_the_model(android, data_dir):
    """The user, 2026-12-04: "es dürfen NUR NEUE einträge an das modell" — the old ones keep the word search."""
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    from guppi.db.engine import session
    from guppi.db.models import Item

    old = items_service.create(ItemType.NOTE, "Altes Rezept", notes="Linsensuppe")
    with session() as s:
        s.get(Item, old.id).created_at = datetime.now() - timedelta(days=30)
    settings.set(embeddings.SINCE_KEY, (datetime.now() - timedelta(days=1)).replace(microsecond=0).isoformat())
    new = items_service.create(ItemType.NOTE, "Neues Rezept", notes="Kürbissuppe")
    embedder = FakeEmbedder()

    vector_index.refresh(embedder=embedder)

    found = {item_id for item_id, _, _ in vector_index.search("suppe rezept", embedder=embedder)}
    assert found == {new.id}


def test_on_the_phone_old_entries_are_still_found_by_their_words(android, data_dir):
    """Review of 1636: the index holds only new entries, but the word half of the search must still see them all —
    else the first new entry in the index pushed every old one out of Ask's answers."""
    from guppi.db.engine import session
    from guppi.db.models import Item, ItemType
    from guppi.services import items as items_service
    from guppi.services import retrieval

    old = items_service.create(ItemType.NOTE, "Linsensuppe Rezept", notes="Linsen, Möhren, Kreuzkümmel")
    with session() as s:
        s.get(Item, old.id).created_at = datetime.now() - timedelta(days=30)
    settings.set(embeddings.SINCE_KEY, (datetime.now() - timedelta(days=1)).replace(microsecond=0).isoformat())
    items_service.create(ItemType.NOTE, "Kürbis kaufen", notes="Hokkaido")
    embedder = FakeEmbedder()
    vector_index.refresh(embedder=embedder)

    found = [hit.item_id for hit in retrieval.search("Linsensuppe Kreuzkümmel", embedder=embedder)]

    assert old.id in found


def test_a_picture_text_in_parts_is_joined(posted):
    _, answers = posted
    answers.append(Answer({"choices": [{"message": {"content": [{"type": "text", "text": "Zeile 1\n"},
                                                                {"type": "text", "text": "Zeile 2"}]}}]}))

    assert cloud_media.read_image(b"\x89PNGx") == "Zeile 1\nZeile 2"


def test_a_question_waits_half_a_minute_at_most_for_its_embedding(posted):
    calls, answers = posted
    answers.append(Answer({"data": [{"index": 0, "embedding": [1, 0]}]}))

    cloud_media.CloudEmbedder().embed(["Frage"])

    assert calls[0]["timeout"] == cloud_media.EMBED_TIMEOUT
