"""Regression: multiprocessing primitives must work while the TUI is running.

Textual swaps sys.stdout/sys.stderr for objects whose fileno() is -1. The
multiprocessing resource tracker passes sys.stderr.fileno() to fork_exec(),
which rejects -1 — so every Lock/Semaphore created after the app starts blew up
with "bad value(s) in fds_to_keep". tqdm creates one for its write lock, which
killed voice input inside faster-whisper's model load.

Run in a subprocess: the resource tracker is per-process and pytest itself may
already have started one, which would mask the bug.
"""

import subprocess
import sys
import textwrap

import pytest

pytest.importorskip("textual")

SCRIPT = """
import multiprocessing, sys
from textual.app import App

{prewarm}

class Probe(App):
    def on_mount(self):
        try:
            multiprocessing.RLock()
            self.outcome = "ok"
        except Exception as error:
            self.outcome = f"{{type(error).__name__}}: {{error}}"
        self.exit()

app = Probe()
app.run(headless=True)
print(app.outcome)
"""


def _run(prewarm: str) -> str:
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(SCRIPT.format(prewarm=prewarm))],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip().splitlines()[-1]


def test_locks_work_inside_a_running_tui_after_prewarming():
    prewarm = "from workplanner.bootstrap import prewarm_multiprocessing\nprewarm_multiprocessing()"
    assert _run(prewarm) == "ok"


def test_textual_replaces_stdio_with_an_invalid_fileno():
    """Documents the upstream behaviour the prewarm works around. If this ever
    stops being true, prewarm_multiprocessing() can go."""
    script = textwrap.dedent(
        """
        import sys
        from textual.app import App

        class Probe(App):
            def on_mount(self):
                self.outcome = sys.stderr.fileno()
                self.exit()

        app = Probe()
        app.run(headless=True)
        print(app.outcome)
        """
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "-1"
