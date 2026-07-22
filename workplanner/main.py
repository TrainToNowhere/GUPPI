"""Entry point: init DB, apply language setting, start the Flet app."""

from __future__ import annotations

import flet as ft

from workplanner.bootstrap import init_app
from workplanner.ui.app import main as app_main


def run() -> None:
    init_app()
    ft.app(target=app_main)


if __name__ == "__main__":
    run()
