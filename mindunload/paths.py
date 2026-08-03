"""Filesystem locations for app data (DB, logs). Kept out of the repo."""

from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "MindUnloadDesktop"

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    """Static files Flet serves to the UI — the bundled Inter font files."""
    return PROJECT_ROOT / "mindunload" / "ui" / "assets"


def data_dir() -> Path:
    d = Path(user_data_dir(APP_NAME, appauthor=False))
    d.mkdir(parents=True, exist_ok=True)
    return d


def recordings_dir() -> Path:
    """Where meeting recordings are kept — next to the database, never in the
    repo, so the audio lives and dies with the app's data."""
    d = data_dir() / "recordings"
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "mindunload.db"


def db_url() -> str:
    return f"sqlite:///{db_path()}"


def log_path() -> Path:
    return data_dir() / "mindunload.log"
