"""The text of a file the user picks in the chat.

The chat reads a picture with the same OCR as a screen snapshot; a document is
converted to text instead — PDF, Word, Excel, PowerPoint, HTML and the plain
text formats. The text lands in the chat input, so the user sees what goes out
before sending it. Nothing is stored: the file is read once and forgotten.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import PurePath

from guppi.services.clipboard import IMAGE_SUFFIXES

# A chat input is not a document archive: a bigger file is a mistake, not a note.
MAX_BYTES = 25 * 1024 * 1024

# Read as text directly — no converter needed, nothing to lose.
TEXT_SUFFIXES = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".log", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml",
    ".json", ".xml", ".py", ".js", ".ts", ".vue", ".css", ".sql", ".sh", ".java", ".kt", ".php", ".go", ".rs",
}

# Converted by markitdown (on the phone by its converters, _convert_directly).
DOCUMENT_SUFFIXES = {".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm", ".epub"}

SUPPORTED_SUFFIXES = TEXT_SUFFIXES | DOCUMENT_SUFFIXES | IMAGE_SUFFIXES


class UnsupportedFile(ValueError):
    """The file type is not one the chat can read."""


class FileTooLarge(ValueError):
    """The file is bigger than MAX_BYTES."""


@dataclass(frozen=True)
class FileText:
    text: str
    degraded: bool = False


def suffix_of(filename: str) -> str:
    return PurePath(filename or "").suffix.lower()


def text_of(data: bytes, filename: str) -> FileText:
    """The text of a file, by its suffix: OCR, direct decoding or conversion."""
    if len(data) > MAX_BYTES:
        raise FileTooLarge(filename)
    suffix = suffix_of(filename)
    if suffix in IMAGE_SUFFIXES:
        from guppi.services import screens

        shot = screens.snapshot_of(data)
        return FileText(shot.text, shot.degraded)
    if suffix in TEXT_SUFFIXES:
        return FileText(_decode(data))
    if suffix in DOCUMENT_SUFFIXES:
        return FileText(_convert(data, suffix))
    raise UnsupportedFile(suffix or filename)


def _decode(data: bytes) -> str:
    # UTF-8 first (with or without BOM); cp1252 catches files written by older
    # Windows tools, and it never fails.
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _convert(data: bytes, suffix: str) -> str:
    # Imported here: markitdown pulls pandas and pdfminer in, and most chats
    # never see a document.
    try:
        from markitdown import MarkItDown, StreamInfo
    except ImportError:
        # The phone: markitdown needs magika, magika needs onnxruntime, which has no Android build. The converters
        # markitdown itself uses do the work (the user, 2026-12-04: "funktion soll weitestgehend identisch sein").
        return _convert_directly(data, suffix)

    result = MarkItDown(enable_plugins=False).convert_stream(
        io.BytesIO(data), stream_info=StreamInfo(extension=suffix)
    )
    return result.text_content or ""


def _convert_directly(data: bytes, suffix: str) -> str:
    if suffix == ".pdf":
        from pdfminer.high_level import extract_text

        return extract_text(io.BytesIO(data))
    if suffix == ".docx":
        import mammoth

        return mammoth.convert_to_markdown(io.BytesIO(data)).value
    if suffix == ".xlsx":
        return _sheets_as_tables(data)
    if suffix == ".pptx":
        return _slides_as_text(data)
    if suffix in (".html", ".htm"):
        from bs4 import BeautifulSoup
        from markdownify import markdownify

        soup = BeautifulSoup(_decode(data), "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        return markdownify(str(soup)).strip()
    raise UnsupportedFile(suffix)  # .epub: only with markitdown


def _sheets_as_tables(data: bytes) -> str:
    """Every sheet a markdown table, as markitdown writes them."""
    import openpyxl

    workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for sheet in workbook.worksheets:
        rows = [["" if cell is None else str(cell) for cell in row] for row in sheet.iter_rows(values_only=True)]
        rows = [row for row in rows if any(row)]
        if not rows:
            continue
        lines = [f"## {sheet.title}", "", "| " + " | ".join(rows[0]) + " |", "|" + " --- |" * len(rows[0])]
        lines += ["| " + " | ".join(row) + " |" for row in rows[1:]]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def _slides_as_text(data: bytes) -> str:
    from pptx import Presentation

    deck = Presentation(io.BytesIO(data))
    parts = []
    for number, slide in enumerate(deck.slides, 1):
        texts = [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame and shape.text_frame.text]
        parts.append(f"<!-- Slide number: {number} -->\n" + "\n".join(texts))
    return "\n\n".join(parts)
