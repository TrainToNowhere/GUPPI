"""Image paths in text copied to the clipboard.

A file manager and many screenshot tools copy a *path* to a picture, not its
pixels. The browser can hand that text to the local API, which reads the file
and runs the same OCR as a screen snapshot. Only files with an image suffix are
accepted; a copied document path is not silently OCR'd.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlparse

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


def image_paths(text: str) -> list[Path]:
    """Image paths in a copied text block (one per line, plain or file://)."""
    paths: list[Path] = []
    for line in (text or "").splitlines():
        candidate = line.strip().strip("\x00")
        if not candidate:
            continue
        if candidate.lower().startswith("file://"):
            parsed = urlparse(candidate)
            if parsed.scheme != "file":
                continue
            candidate = unquote(parsed.path)
        path = Path(candidate).expanduser()
        if path.suffix.lower() in IMAGE_SUFFIXES and path.is_file():
            paths.append(path)
    return paths
