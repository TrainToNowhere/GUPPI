"""Startup before any UI exists: logging, database, migrations, language.

Called by the entry point before any UI exists, so the window never owns the
initialisation order. Logging goes first — a migration that blows up should end
up in the log file too.
"""

from __future__ import annotations

import logging

from mindunload import i18n
from mindunload.db.engine import init_db
from mindunload.logging_setup import setup_logging
from mindunload.services import settings as settings_service


def init_app(log_level: int = logging.INFO) -> None:
    setup_logging(log_level)
    init_db()
    i18n.set_language(settings_service.get("language") or "de")
