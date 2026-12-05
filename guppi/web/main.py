"""Entry point: FastAPI on a fixed local port; the terminal names the address
to open in the system browser.

The worker lock inside the runtime guarantees that only one process works the
capture queue even if the app is started twice; a second start names the
address of the running app instead.
"""

from __future__ import annotations

import argparse
import faulthandler
import logging
import os
import socket
import threading
import time
import urllib.request
from pathlib import Path

from guppi import paths
from guppi.paths import log_path
from guppi.bootstrap import init_app
from guppi.services import autostart
from guppi.worker_lock import WorkerLock
from guppi.web.app import create_app

log = logging.getLogger(__name__)

# A fixed port keeps bookmarks and open tabs valid across restarts.
DEFAULT_PORT = 8765


def _port_free(port: int) -> bool:
    """Whether the server could listen on `port` now.

    With SO_REUSEADDR, as uvicorn binds: a port whose old connections still sit
    in TIME_WAIT after a restart is free for a new server, a port someone
    listens on is not. Without it, a restart said "taken by another program"
    for about a minute (lived in, E64).
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _wait_for_server(url: str, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            # The phone's access token (guard.py, E169): without it the app's own check would be refused.
            token = os.environ.get("GUPPI_ACCESS_TOKEN", "")
            request = urllib.request.Request(url, headers={"X-Guppi-Token": token} if token else {})
            with urllib.request.urlopen(request, timeout=0.5) as response:
                if response.status == 200:
                    return True
        except Exception:  # noqa: BLE001 — the server is still starting
            time.sleep(0.15)
    return False


def _url_file() -> Path:
    return paths.data_dir() / "web.url"


def _running_url() -> str:
    """The address of the frontend that is already running, if it answers."""
    try:
        url = _url_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return url if url and _wait_for_server(f"{url}api/health", timeout=1.0) else ""


def run(debug: bool = False, port: int = DEFAULT_PORT) -> None:
    instance = WorkerLock(paths.data_dir() / "web.lock")
    if not instance.acquire():
        url = _running_url()
        if url:
            print(f"GUPPI is already running: {url}")
        else:
            print("GUPPI is already running.")
        return

    if not _port_free(port):
        print(f"Port {port} is taken by another program — start with --port <number>.")
        return

    init_app()
    autostart.ensure()

    import uvicorn

    app = create_app(start_runtime=True)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="debug" if debug else "warning",
        access_log=debug,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="guppi-web-api")
    thread.start()

    url = f"http://127.0.0.1:{port}/"
    if not _wait_for_server(f"{url}api/health"):
        print("The web API did not start — see the log file.")
        server.should_exit = True
        return
    # Written down so that a second start can name the running app.
    _url_file().write_text(url, encoding="utf-8")
    print(f"GUPPI frontend: {url}", flush=True)

    try:
        while thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        thread.join(timeout=3)


def main() -> None:
    parser = argparse.ArgumentParser(description="GUPPI (FastAPI, served to the system browser)")
    parser.add_argument("--debug", action="store_true", help="show API debug output")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"local API port (default {DEFAULT_PORT})")
    args = parser.parse_args()
    _enable_crash_trace()
    run(debug=args.debug, port=args.port)


# Open for as long as the server runs: faulthandler writes to this descriptor at
# the moment C code crashes, and a closed file would swallow the trace.
_crash_file = None


def _enable_crash_trace() -> None:
    """A crash in C code (audio, OCR, a driver) skips every Python handler and left
    only "double free or corruption" in the log (journal E125). faulthandler writes
    the stack of every thread — into crash.log next to the app's log, because the
    login entry starts the app without a redirect and its stderr goes nowhere."""
    global _crash_file
    _crash_file = open(log_path().with_name("crash.log"), "a", buffering=1, encoding="utf-8")
    faulthandler.enable(file=_crash_file, all_threads=True)


if __name__ == "__main__":
    main()
