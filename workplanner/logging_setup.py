"""Log to a file, never to the console.

Without this the root logger has no handler, so Python's last-resort handler
writes warnings and tracebacks to stderr. In the Flet GUI they vanish into the
launching shell; in the TUI they are swallowed or scribble over the rendered
screen. Either way `log.exception(...)` — the app's only record of *why*
something failed — was unreachable for the user.

Third-party loggers are pinned to WARNING: httpx/huggingface alone emit dozens
of DEBUG lines per transcription and would bury the app's own messages.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from workplanner.paths import log_path

MAX_BYTES = 1_000_000
BACKUP_COUNT = 3

NOISY_LOGGERS = (
    "alembic",
    "asyncio",
    "faster_whisper",
    "filelock",
    "httpcore",
    "httpx",
    "huggingface_hub",
    "markdown_it",
    "urllib3",
)


def setup_logging(level: int = logging.INFO, path: Path | None = None) -> Path:
    """Route the root logger to a rotating file. Returns the file's path."""
    path = path or log_path()
    handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    root = logging.getLogger()
    root.setLevel(level)
    # Replace rather than append: any stderr handler would corrupt the TUI.
    for existing in list(root.handlers):
        root.removeHandler(existing)
        existing.close()
    root.addHandler(handler)

    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    return path
