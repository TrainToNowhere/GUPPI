"""Is the backend running, and stop it — for `make start` and `make stop`.

The backend holds `<data dir>/web.lock` for as long as it runs (web/main.py) and writes its PID into it; the
operating system lets go of the lock when the process ends, however it ends. So "runs" means "someone holds the
lock", and the PID inside says whom to stop. Searching command lines instead (pgrep -f) found the make recipe's
own shell, whose text names the backend's command (the user, 2026-12-09) — and any other shell that mentions it.

Usage: python -m guppi.web.control running|stop
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

from guppi import paths
from guppi.worker_lock import WorkerLock

STOP_SECONDS = 10.0


def lock_path() -> Path:
    return paths.data_dir() / "web.lock"


def running(lock: Path | None = None) -> int | None:
    """The PID of the running backend, or None. Taking the lock for a moment is the test: it is free exactly when
    no backend holds it."""
    lock = Path(lock or lock_path())
    if not lock.exists():
        return None
    probe = WorkerLock(lock)
    if probe.acquire():
        probe.release()
        return None
    try:
        return int(lock.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def stop(lock: Path | None = None, timeout: float = STOP_SECONDS) -> bool:
    """Ask the backend to end (SIGTERM) and wait until its lock is free. True when none runs any more."""
    lock = Path(lock or lock_path())
    pid = running(lock)
    if pid is None:
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if running(lock) is None:
            return True
        time.sleep(0.2)
    return running(lock) is None


def main(argv: list[str] | None = None) -> int:
    command = (argv if argv is not None else sys.argv[1:] or [""])[0]
    if command == "running":
        pid = running()
        if pid is None:
            return 1
        print(f">> GUPPI backend already runs (PID {pid})")
        return 0
    if command == "stop":
        pid = running()
        if pid is None:
            print(">> no GUPPI backend runs")
            return 0
        if stop():
            print(f"GUPPI backend gestoppt (PID {pid}).")
            return 0
        print(f">> GUPPI backend still runs after {STOP_SECONDS:.0f} s (PID {pid})")
        return 1
    print("usage: python -m guppi.web.control running|stop", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
