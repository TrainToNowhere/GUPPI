"""colibri sleeps when nobody needs it and wakes for the next job (#1733, the user 2026-12-09: 15 minutes).

colibri holds 18 GB of RAM and 3 GB of the card while it runs, and works a few minutes a day (E195). Measured (E196):
from `make colibri-start` until it answers 15 s, the first request after it about 5 s slower than warm — the warm
start from its history removed the cold start of E70. So:

- **Sleep.** After IDLE_SECONDS without a request of this app, and only while colibri serves nobody (`/health`), the
  app's minute loop runs `make colibri-stop`.
- **Wake.** A job that finds no model (`ColibriClient.for_model`) runs `make colibri-start` in the background, at most
  once per WAKE_EVERY; the capture waits as it always did for a server that is still loading.
- **Ahead of time.** When the chat input gets the focus (`prepare`, #1739), a sleeping colibri is woken right away.
- **Background work** (the summaries' backlog, `background()`) neither wakes it nor keeps it awake: a backlog of a
  hundred notes, one every quarter hour, would otherwise never let it sleep.

Only for a colibri this checkout starts: the default local address and the repository's Makefile. A colibri
elsewhere, or a phone, is left alone.
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

IDLE_SECONDS = 15 * 60
WAKE_EVERY = 60.0
REPO = Path(__file__).resolve().parents[2]
# Without the pip install `make` would otherwise check for at every start (autostart.py does the same).
_NO_INSTALL = ("-o", ".venv/.install-stamp")

_last_use = time.monotonic()
_last_wake: float | None = None
_local = threading.local()


def _ours() -> bool:
    from guppi.llm import colibri

    return colibri.base_url() == colibri.DEFAULT_BASE_URL and (REPO / "Makefile").is_file()


def _served() -> bool:
    from guppi.llm import colibri

    return bool(colibri.served_model())


def _in_background() -> bool:
    return getattr(_local, "background", False)


@contextlib.contextmanager
def background():
    """Work nobody waits for: it uses colibri while it is awake, and only then."""
    before = _in_background()
    _local.background = True
    try:
        yield
    finally:
        _local.background = before


def note_use() -> None:
    """A request of this app reached colibri: the idle minutes start again."""
    global _last_use
    if not _in_background():
        _last_use = time.monotonic()


def wake(now: float | None = None) -> None:
    """A job found no model: start colibri, unless a start already ran within the last minute."""
    global _last_wake, _last_use
    if _in_background() or not _ours():
        return
    now = time.monotonic() if now is None else now
    if _last_wake is not None and now - _last_wake < WAKE_EVERY:
        return
    _last_wake = _last_use = now
    log.info("colibri: waking it for a job")
    _make("colibri-start", wait=False)


def prepare(now: float | None = None) -> None:
    """The user is about to capture (the chat input got the focus, #1739): wake a sleeping colibri now, so it is up
    by the time the sentence is typed — an awake one counts this as use and stays awake."""
    if not _ours():
        return
    if _served():
        note_use()
    else:
        wake(now)


def sleep_if_idle(now: float | None = None) -> bool:
    """Stop colibri after IDLE_SECONDS without a request, when it serves nobody. True when it was put to sleep."""
    now = time.monotonic() if now is None else now
    if now - _last_use < IDLE_SECONDS or not _ours() or not _served():
        return False
    from guppi.llm import colibri

    if not colibri._idle(colibri.base_url()):
        return False
    log.info("colibri: no request for %d minutes, putting it to sleep", IDLE_SECONDS // 60)
    _make("colibri-stop", wait=True)
    return True


def _make(target: str, wait: bool) -> None:
    command = ["make", "-C", str(REPO), *_NO_INSTALL, "--no-print-directory", target]
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,  # the started colibri outlives a restart of the app
        )
        if wait:
            process.wait(timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        log.warning("colibri: make %s failed: %s", target, error)
