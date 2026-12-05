"""Startup before any UI exists: logging, database, migrations, language.

Called by the entry point before any UI exists, so the window never owns the
initialisation order. Logging goes first — a migration that blows up should end
up in the log file too.
"""

from __future__ import annotations

import logging

from guppi import i18n
from guppi.db.engine import init_db
from guppi.logging_setup import setup_logging
from guppi.services import settings as settings_service


def init_app(log_level: int = logging.INFO) -> None:
    setup_logging(log_level)
    init_db()
    i18n.set_language(settings_service.get("language") or "de")
    _relink_imported_turns()


def _relink_imported_turns() -> None:
    """Chat bubbles of turns from another device link this database's entries (task 1638). Never stops a start."""
    from guppi.services import mail_sync

    try:
        mail_sync.relink_imported_turns()
    except Exception:  # noqa: BLE001 — a repair of links is not worth a failed start
        logging.getLogger(__name__).warning("relinking imported chat turns failed", exc_info=True)
