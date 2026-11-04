"""Filesystem locations for app data (DB, logs). Kept out of the repo."""

import os
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "MindUnloadDesktop"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    """Static files the web UI serves — the bundled Inter font files."""
    return PROJECT_ROOT / "mindunload" / "web" / "assets"


def data_dir() -> Path:
    """The app's data folder.

    MINDUNLOAD_DATA_DIR overrides it, so a probe or a smoke test can run against
    a throwaway copy instead of the real database. Without the override, an
    experiment of "just one setting" silently rewrites what the user had — which
    has happened here twice, and both times to a setting nobody was watching.
    """
    override = os.environ.get("MINDUNLOAD_DATA_DIR")
    d = Path(override) if override else Path(user_data_dir(APP_NAME, appauthor=False))
    d.mkdir(parents=True, exist_ok=True)
    return d


def recordings_dir() -> Path:
    """Where meeting recordings are kept — next to the database, never in the
    repo, so the audio lives and dies with the app's data."""
    d = data_dir() / "recordings"
    d.mkdir(parents=True, exist_ok=True)
    return d


def screen_dir() -> Path:
    """Pictures taken of the shared screen during a meeting, and the OCR model.

    Next to the recordings on purpose: a snapshot belongs to a recording and is
    as sensitive as it — same folder, same lifetime, deleted with the capture.
    """
    d = data_dir() / "recordings"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ocr_dir() -> Path:
    """Where the OCR recognition model is kept once it has been fetched — the
    same arrangement as the Piper voice: a file in the data dir, not in the
    repository, and fetched once."""
    d = data_dir() / "ocr"
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "mindunload.db"


def db_url() -> str:
    return f"sqlite:///{db_path()}"


def log_path() -> Path:
    return data_dir() / "mindunload.log"
