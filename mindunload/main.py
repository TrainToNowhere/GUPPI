"""Compatibility entry point: start the desktop app."""

from __future__ import annotations

from mindunload.web.main import main


def run() -> None:
    main()


if __name__ == "__main__":
    run()
