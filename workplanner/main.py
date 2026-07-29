"""Entry point: init DB, apply language setting, start the Flet app."""

from __future__ import annotations

import flet as ft

from workplanner import paths
from workplanner.bootstrap import init_app
from workplanner.ui.app import main as app_main


def run() -> None:
    init_app()
    # assets_dir makes the bundled Inter files reachable under /fonts, so the
    # design system's typeface loads without a network round trip.
    ft.app(target=app_main, assets_dir=str(paths.assets_dir()))


if __name__ == "__main__":
    run()
