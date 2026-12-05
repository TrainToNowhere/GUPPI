"""Files picked in the chat are read to text: directly, by OCR or by conversion."""

from __future__ import annotations

import io
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from guppi.services import documents, voice
from guppi.services.screens import Snapshot
from guppi.llm import colibri
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(colibri, "list_models", lambda: [])  # no server asked from a test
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


# --- without markitdown: the phone (magika needs onnxruntime, which has no Android build) ----------------------------

@pytest.fixture
def no_markitdown(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "markitdown", None)


def _pdf(text: str) -> bytes:
    """A one-page PDF with one line of text, offsets computed — no PDF library needed."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_a_pdf_is_read_without_markitdown(no_markitdown):
    assert "Rechnung Nummer 42" in documents.text_of(_pdf("Rechnung Nummer 42"), "rechnung.pdf").text


def test_an_excel_sheet_is_read_without_markitdown(no_markitdown):
    openpyxl = pytest.importorskip("openpyxl")
    workbook = openpyxl.Workbook()
    workbook.active.append(["Artikel", "Menge"])
    workbook.active.append(["Kaffee", 2])
    buffer = io.BytesIO()
    workbook.save(buffer)

    text = documents.text_of(buffer.getvalue(), "liste.xlsx").text
    assert "| Kaffee | 2 |" in text


def test_a_slide_deck_is_read_without_markitdown(no_markitdown):
    pptx = pytest.importorskip("pptx")
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Folientitel"
    buffer = io.BytesIO()
    deck.save(buffer)

    assert "Folientitel" in documents.text_of(buffer.getvalue(), "vortrag.pptx").text


def test_a_web_page_is_read_without_markitdown(no_markitdown):
    html = "<html><body><h1>Rezept</h1><p>200 g Mehl</p><script>x()</script></body></html>".encode()

    text = documents.text_of(html, "rezept.html").text
    assert "Rezept" in text and "200 g Mehl" in text and "x()" not in text


def test_a_word_file_is_read_without_markitdown(no_markitdown):
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as docx:
        docx.writestr("[Content_Types].xml", (
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>'))
        docx.writestr("_rels/.rels", (
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>'))
        docx.writestr("word/document.xml", (
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>Protokoll vom Montag</w:t></w:r></w:p></w:body></w:document>'))

    assert "Protokoll vom Montag" in documents.text_of(buffer.getvalue(), "protokoll.docx").text
