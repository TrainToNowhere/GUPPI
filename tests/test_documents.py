"""Files picked in the chat are read to text: directly, by OCR or by conversion."""

from __future__ import annotations

import io
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from guppi.services import documents, ollama_check, voice
from guppi.services.screens import Snapshot
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(ollama_check, "check", lambda url, models: ollama_check.OllamaStatus(reachable=True))
    monkeypatch.setattr(ollama_check, "list_models", lambda *a, **k: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


def _post(client, data: bytes, name: str):
    return client.post("/api/chat/file", content=data, headers={"X-Filename": quote(name)})


def test_a_text_file_is_decoded_as_it_is():
    assert documents.text_of("Grüße\nzweite Zeile".encode(), "notiz.md").text == "Grüße\nzweite Zeile"


def test_a_windows_text_file_still_reads():
    assert documents.text_of("Grüße".encode("cp1252"), "alt.txt").text == "Grüße"


def test_a_picture_goes_through_the_ocr(monkeypatch):
    from datetime import datetime

    monkeypatch.setattr(
        "guppi.services.screens.snapshot_of",
        lambda data: Snapshot(at=datetime.now(), text="vom Bild", png=data, degraded=False),
    )
    assert documents.text_of(b"png", "Foto.PNG").text == "vom Bild"


def test_an_excel_sheet_is_converted():
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    workbook.active.append(["Artikel", "Menge"])
    workbook.active.append(["Kaffee", 2])
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = documents.text_of(buffer.getvalue(), "liste.xlsx").text
    assert "Kaffee" in text and "Menge" in text


def test_a_slide_deck_is_converted():
    pptx = pytest.importorskip("pptx")
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Folientitel"
    buffer = io.BytesIO()
    deck.save(buffer)

    assert "Folientitel" in documents.text_of(buffer.getvalue(), "vortrag.pptx").text


def test_an_unknown_type_is_refused():
    with pytest.raises(documents.UnsupportedFile):
        documents.text_of(b"\x00\x01", "programm.exe")


def test_a_huge_file_is_refused(monkeypatch):
    monkeypatch.setattr(documents, "MAX_BYTES", 3)
    with pytest.raises(documents.FileTooLarge):
        documents.text_of(b"four", "a.txt")


def test_the_api_returns_the_text_of_a_file(client):
    response = _post(client, "Hallo Welt".encode(), "Ünïcode name.txt")

    assert response.status_code == 200
    assert response.json() == {"text": "Hallo Welt", "degraded": False}


def test_the_api_says_which_type_it_cannot_read(client):
    response = _post(client, b"MZ", "setup.exe")

    assert response.status_code == 415
    assert ".exe" in response.json()["detail"]


def test_the_api_refuses_an_empty_file(client):
    assert _post(client, b"", "leer.txt").status_code == 400
