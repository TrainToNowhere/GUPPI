"""`make start` / `make stop` find the backend by the lock it holds, not by searching command lines.

Searching command lines (pgrep -f) found the make recipe's own shell, whose text names the backend's command: start
said "already runs" and started nothing (the user, 2026-12-09).
"""

from __future__ import annotations

import subprocess
import sys
import time

from guppi.web import control

HOLDER = """
import sys, time
from guppi.worker_lock import WorkerLock
lock = WorkerLock(sys.argv[1])
assert lock.acquire()
print("ready", flush=True)
time.sleep(60)
"""


def _holder(lock):
    child = subprocess.Popen([sys.executable, "-c", HOLDER, str(lock)], stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == "ready"
    return child


def test_nothing_runs_without_a_lock_holder(tmp_path):
    lock = tmp_path / "web.lock"
    assert control.running(lock) is None
    lock.write_text("4242\n")  # left behind by a backend that is gone
    assert control.running(lock) is None


def test_a_shell_naming_the_backend_is_not_the_backend(tmp_path):
    """The recipe's shell, whose command line holds "-m guppi.web.main", holds no lock."""
    shell = subprocess.Popen(["sh", "-c", "sleep 30 # -m guppi.web.main"])
    try:
        assert control.running(tmp_path / "web.lock") is None
    finally:
        shell.kill()
        shell.wait()


def test_the_running_backend_is_found_and_stopped(tmp_path):
    lock = tmp_path / "web.lock"
    child = _holder(lock)
    try:
        assert control.running(lock) == child.pid

        assert control.stop(lock, timeout=5) is True

        assert child.wait(timeout=5) is not None
        assert control.running(lock) is None
    finally:
        child.kill()
        child.wait()


def test_stopping_when_nothing_runs_is_fine(tmp_path):
    assert control.stop(tmp_path / "web.lock", timeout=1) is True


def test_a_backend_that_does_not_end_is_reported(tmp_path, monkeypatch):
    lock = tmp_path / "web.lock"
    child = _holder(lock)
    try:
        monkeypatch.setattr(control.os, "kill", lambda pid, sig: None)  # the signal goes nowhere
        started = time.monotonic()

        assert control.stop(lock, timeout=0.5) is False
        assert time.monotonic() - started < 3
    finally:
        monkeypatch.undo()  # Popen.kill goes through os.kill as well
        child.kill()
        child.wait()
