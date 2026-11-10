"""Entry point: FastAPI in a thread, pywebview window on the local API.

The worker lock inside the runtime guarantees that only one process works the
capture queue even if the app is started twice.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from guppi import paths
from guppi.bootstrap import init_app
from guppi.services import autostart
from guppi.worker_lock import WorkerLock
from guppi.web.app import create_app

log = logging.getLogger(__name__)


def _add_system_gtk_path() -> None:
    """A venv usually cannot see the distro's PyGObject; pywebview's GTK backend needs it."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import gi  # noqa: F401
        return
    except ImportError:
        pass
    for candidate in ("/usr/lib/python3/dist-packages", "/usr/local/lib/python3/dist-packages"):
        if Path(candidate).is_dir():
            sys.path.append(candidate)
            return


def _media_plugin_hint() -> str | None:
    """WebKitGTK needs gst-plugins-bad for its media backend.

    Without it WebKit starts with two warnings (no WebVTT encoder, no
    fakevideosink) and HTML audio playback is degraded. The warning comes from
    WebKit itself and cannot be switched off from pywebview, so the launcher
    says what the machine is missing and how to fix it.
    """
    if not sys.platform.startswith("linux"):
        return None
    tool = shutil.which("gst-inspect-1.0")
    if tool is None:
        return "WebKit media needs GStreamer: install gstreamer1.0-plugins-bad (and -good)."
    try:
        done = subprocess.run(
            [tool, "fakevideosink"], capture_output=True, text=True, timeout=3
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return (
            "WebKit's media backend is incomplete: install gstreamer1.0-plugins-bad "
            "for audio playback and WebVTT (sudo apt install gstreamer1.0-plugins-bad)."
        )
    return None


def _allow_media_permissions(window) -> None:
    """Answer WebKitGTK's microphone permission request for this window.

    pywebview sets ``enable-media-stream`` but does not connect the
    ``permission-request`` signal, and WebKit's default is to deny — so
    ``getUserMedia`` in the meeting recorder fails with ``NotAllowedError``.
    The page is the app's own local page and the user pressed its mic button;
    there is no third-party origin to protect here.
    """
    if not sys.platform.startswith("linux"):
        return
    try:
        from gi.repository import WebKit2
        from webview.platforms import gtk as gtk_backend
    except Exception:  # noqa: BLE001 — a missing GTK backend is handled by pywebview itself
        log.debug("could not install the WebKit media permission handler", exc_info=True)
        return

    # webview.start() calls us before the native BrowserView is created. Wait
    # for it instead of racing the page load; the window is created right after.
    deadline = time.monotonic() + 10
    view = None
    while time.monotonic() < deadline:
        browser = gtk_backend.BrowserView.instances.get(window.uid)
        view = getattr(browser, "webview", None)
        if view is not None:
            break
        time.sleep(0.05)
    if view is None:
        log.warning("WebKit view not found; microphone permission handler not installed")
        return

    def on_permission_request(_view, request) -> bool:
        if isinstance(request, WebKit2.UserMediaPermissionRequest):
            request.allow()
            return True
        return False

    view.connect("permission-request", on_permission_request)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(url: str, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=0.5) as response:
                if response.status == 200:
                    return True
        except Exception:  # noqa: BLE001 — the server is still starting
            time.sleep(0.15)
    return False


class WindowApi:
    """The small JS bridge for the custom title bar.

    All state and the pywebview window stay private (leading underscore).
    pywebview 6 recursively introspects public attributes of ``js_api`` and
    tries to expose them to JavaScript; a public ``window`` attribute made it
    walk the GTK objects (``window.native.widget`` …) and log "unable to get the
    value" errors on every start. Only the three methods below need to be
    visible.
    """

    def __init__(self) -> None:
        self._window = None
        self._maximized = False

    def _gtk_window(self):
        # GTK sets window.native to the Gtk.ApplicationWindow itself; other
        # pywebview backends use a wrapper with a .window attribute.
        native = getattr(self._window, "native", None)
        if native is None:
            return None
        if hasattr(native, "begin_move_drag"):
            return native
        return getattr(native, "window", None)

    def minimize(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def toggle_maximize(self) -> bool:
        """Maximize or restore through GTK itself.

        pywebview's ``restore()`` only deiconifies; it does not unmaximize, so
        the old implementation could maximize once and never come back.
        """
        gtk_window = self._gtk_window()
        if gtk_window is None:
            return False
        if gtk_window.is_maximized():
            gtk_window.unmaximize()
            self._maximized = False
        else:
            gtk_window.maximize()
            self._maximized = True
        return self._maximized

    def start_drag(self, x: float = 0, y: float = 0) -> None:
        """Ask the window manager to move the window.

        ``window.move()`` is a no-op on Wayland; begin_move_drag is the GTK
        primitive that works on both X11 and Wayland and keeps the OS's own
        drag semantics.
        """
        gtk_window = self._gtk_window()
        if gtk_window is None:
            return
        try:
            from gi.repository import Gtk

            gtk_window.begin_move_drag(
                1, int(x), int(y), Gtk.get_current_event_time()
            )
        except Exception:  # noqa: BLE001 — a failed drag must not break the window
            log.debug("could not start a window drag", exc_info=True)

    def close(self) -> None:
        if self._window is not None:
            self._window.destroy()


def _url_file() -> Path:
    return paths.data_dir() / "web.url"


def _running_url() -> str:
    """The address of the frontend that is already running, if it answers."""
    try:
        url = _url_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return url if url and _wait_for_server(f"{url}api/health", timeout=1.0) else ""


def run(
    debug: bool = False,
    browser_only: bool = False,
    port: int | None = None,
) -> None:
    instance = WorkerLock(paths.data_dir() / "web.lock")
    if not instance.acquire():
        url = _running_url()
        print(f"GUPPI web frontend is already running: {url}" if url else "GUPPI web frontend is already running.")
        return

    _add_system_gtk_path()
    init_app()
    autostart.ensure()
    hint = _media_plugin_hint()
    if hint:
        print(hint)

    import uvicorn

    port = port or _free_port()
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
    if not _wait_for_server(f"http://127.0.0.1:{port}/api/health"):
        print("The web API did not start — see the log file.")
        server.should_exit = True
        return
    # The port is free-chosen on every start, so the address is said out loud —
    # and written down, so a second start can name it too.
    _url_file().write_text(url, encoding="utf-8")
    print(f"GUPPI frontend: {url}", flush=True)

    if browser_only:
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            server.should_exit = True
        return

    try:
        import webview
    except ImportError:
        print("pywebview is not installed — opening the system browser instead.")
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            server.should_exit = True
        return

    api = WindowApi()
    window = webview.create_window(
        "GUPPI",
        url,
        maximized=True,
        min_size=(1100, 680),
        background_color="#131318",
        transparent=True,
        frameless=True,
        easy_drag=False,
        # Text in entries and chats must be selectable with the mouse so it can
        # be copied out of the app.
        text_select=True,
        js_api=api,
    )
    api._window = window

    def shutdown() -> None:
        server.should_exit = True
        # GTK may keep its application loop alive after the last window on some
        # desktops. The daemon timer is the safety net: if webview.start returns
        # normally the process exits on its own; if the loop is stuck, the timer
        # ends it instead of leaving a windowless GUPPI in the background.
        timer = threading.Timer(1.5, lambda: os._exit(0))
        timer.daemon = True
        timer.start()

    window.events.closed += shutdown
    gui = "gtk" if sys.platform.startswith("linux") else None
    try:
        webview.start(
            gui=gui,
            debug=debug,
            func=_allow_media_permissions,
            args=(window,),
        )
    except Exception:  # noqa: BLE001 — a missing GUI backend must not eat the app
        log.exception("the native webview backend could not start")
        print("The native window could not start — opening the system browser instead.")
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
        thread.join(timeout=3)


def main() -> None:
    parser = argparse.ArgumentParser(description="GUPPI web frontend (FastAPI + pywebview)")
    parser.add_argument("--debug", action="store_true", help="show webview/API debug output")
    parser.add_argument("--browser", action="store_true", help="open the system browser instead of pywebview")
    parser.add_argument("--port", type=int, default=None, help="fixed local API port")
    args = parser.parse_args()
    run(debug=args.debug, browser_only=args.browser, port=args.port)


if __name__ == "__main__":
    main()
