"""Entry point for the terminal frontend: ``workplanner-tui``.

Running this next to the desktop app is fine: an OS-level lock
(workplanner/worker_lock.py) decides which instance processes the capture
outbox, and the other one takes over when it exits. --no-worker only exists to
opt out of that competition entirely.
"""

from __future__ import annotations

import argparse
import logging

from workplanner.bootstrap import init_app
from workplanner.paths import log_path
from workplanner.tui.app import WorkPlannerApp


def run(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="workplanner-tui", description="Work Planner in the terminal")
    parser.add_argument(
        "--no-worker",
        action="store_true",
        help="never process the capture outbox, not even when no other instance holds the lock",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help=f"log at DEBUG level into {log_path()}",
    )
    args = parser.parse_args(argv)

    init_app(logging.DEBUG if args.debug else logging.INFO)
    WorkPlannerApp(run_worker_loop=not args.no_worker).run()


if __name__ == "__main__":
    run()
