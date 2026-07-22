"""Frontend-independent startup: logging, database, migrations, language.

Both frontends (Flet GUI, Textual TUI) call this before building any UI, so
neither owns the initialisation order. Logging goes first — a migration that
blows up should end up in the log file too.
"""

from __future__ import annotations

import logging
import multiprocessing

from workplanner import i18n
from workplanner.db.engine import init_db
from workplanner.logging_setup import setup_logging
from workplanner.services import settings as settings_service

log = logging.getLogger(__name__)


def prewarm_multiprocessing() -> None:
    """Start the multiprocessing resource tracker while stdio is still real.

    Textual replaces sys.stdout/sys.stderr with objects whose fileno() is -1.
    multiprocessing.resource_tracker._launch() passes sys.stderr.fileno() to
    fork_exec(), which rejects -1 with "bad value(s) in fds_to_keep" — so *any*
    multiprocessing primitive created after the TUI starts fails. tqdm creates
    one lazily for its write lock, which is how a dictation used to die inside
    faster-whisper's model load.

    The tracker is launched once per process, so doing it here makes every
    later Lock/Semaphore work, whoever creates it.
    """
    try:
        multiprocessing.RLock()
    except Exception:  # noqa: BLE001 — a platform without it must not block startup
        log.warning("could not prewarm the multiprocessing resource tracker", exc_info=True)


def init_app(log_level: int = logging.INFO) -> None:
    setup_logging(log_level)
    prewarm_multiprocessing()
    init_db()
    i18n.set_language(settings_service.get("language") or "de")
