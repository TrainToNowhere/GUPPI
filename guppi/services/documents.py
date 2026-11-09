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

# Converted by markitdown.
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
    from markitdown import MarkItDown, StreamInfo

    result = MarkItDown(enable_plugins=False).convert_stream(
        io.BytesIO(data), stream_info=StreamInfo(extension=suffix)
    )
    return result.text_content or ""
