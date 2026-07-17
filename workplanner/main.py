"""Entry point: init DB, apply language setting, start the Flet app."""

from __future__ import annotations

import flet as ft

from workplanner import i18n
from workplanner.db.engine import init_db
from workplanner.services import settings as settings_service
from workplanner.ui.app import main as app_main


def run() -> None:
    init_db()
    i18n.set_language(settings_service.get("language") or "de")
    ft.app(target=app_main)


if __name__ == "__main__":
    run()
