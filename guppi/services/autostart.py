"""Start GUPPI with the desktop session (Linux XDG autostart).

The app is a background companion: reminders only work when it is running.
Waiting for the user to click an icon in the morning is exactly the kind of
friction this app is meant to remove, so it registers itself once under
``~/.config/autostart`` and is then started by the desktop session like any
other login application.

The file is an ordinary ``.desktop`` entry, not a systemd unit: it works in
GNOME, KDE, XFCE and the other freedesktop desktops without root, and it can be
switched off in the app's settings. A marker key (``X-GUPPI-Autostart``)
makes sure the app only ever removes a file it wrote itself.
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

from guppi.services import settings

SETTING_KEY = "autostart"
DEFAULT = "1"
FILE_NAME = "guppi.desktop"
MARKER = "X-GUPPI-Autostart=true"
# The checkout the app runs from: its Makefile knows how colibri is started
# (model, GPU settings, the supervisor). Absent for an app installed elsewhere.
REPO = Path(__file__).resolve().parents[2]


def is_supported() -> bool:
    """Only Linux uses XDG autostart; elsewhere the switch is offered disabled."""
    return sys.platform.startswith("linux")


def owns_login_entry() -> bool:
    """Whether this instance is the app the login entry starts.

    The entry runs the app on its default data folder; an instance on another
    one (GUPPI_DATA_DIR: a probe, a smoke test, a second clone) is not that
    app. A fresh clone started that way rewrote the user's entry to its own
    throwaway interpreter (2026-11-27) — the next login would have started
    the copy.
    """
    override = (os.environ.get("GUPPI_DATA_DIR") or "").strip()
    if not override:
        return True
    from platformdirs import user_data_dir

    from guppi.paths import APP_NAME

    default = Path(user_data_dir(APP_NAME, appauthor=False))
    return Path(override).expanduser().resolve() == default.resolve()


def config_home() -> Path:
    """``$XDG_CONFIG_HOME`` or its documented fallback, ``~/.config``."""
    configured = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    return Path(configured).expanduser() if configured else Path.home() / ".config"


def desktop_path() -> Path:
    return config_home() / "autostart" / FILE_NAME


def launch_command() -> list[str]:
    """The command a login session runs.

    ``sys.executable`` is the interpreter the app is running in — the virtualenv
    from ``make setup``, a system Python, or a pipx environment. The module form
    is stable for all three and needs no console script on ``PATH``.

    Run from its checkout, the login also starts colibri first (#1730): `make
    colibri-start` returns at once when one already answers and otherwise
    starts it in the background under its supervisor. The app then replaces the
    shell, so the session's process is the app itself.
    """
    app = [sys.executable, "-m", "guppi.web.main"]
    if not (REPO / "Makefile").is_file():
        return app
    # -o: never reinstall the dependencies at login (colibri-start depends on the install stamp).
    colibri = f"make -C {shlex.quote(str(REPO))} -o .venv/.install-stamp colibri-start >/dev/null 2>&1"
    return ["sh", "-c", f"{colibri}; exec {' '.join(shlex.quote(part) for part in app)}"]


def _exec_argument(part: str) -> str:
    """One argument of an Exec line, quoted the way the Desktop Entry spec reads it: in double quotes, with
    `"`, `` ` ``, `$` and `\\` escaped, and `%` doubled (a field code otherwise)."""
    part = part.replace("%", "%%")
    if part and not any(c in part for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return part
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in part)
    return f'"{escaped}"'


def _entry() -> str:
    command = " ".join(_exec_argument(part) for part in launch_command())
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=GUPPI\n"
        "Comment=General Unit Primary Peripheral Interface\n"
        f"Exec={command}\n"
        "Terminal=false\n"
        "StartupNotify=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        f"{MARKER}\n"
    )


def is_enabled() -> bool:
    path = desktop_path()
    try:
        return MARKER in path.read_text(encoding="utf-8")
    except OSError:
        return False


def enable() -> Path | None:
    """Write (or refresh) the login entry. Returns the file, or None off Linux
    and in an instance that is not the app the entry starts."""
    if not is_supported() or not owns_login_entry():
        return None
    path = desktop_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    content = _entry()
    try:
        if path.read_text(encoding="utf-8") == content:
            return path
    except OSError:
        pass
    path.write_text(content, encoding="utf-8")
    return path


def disable() -> None:
    """Remove the entry — but only the one this app wrote, and only from the
    app the entry starts."""
    if not is_supported() or not owns_login_entry():
        return
    path = desktop_path()
    try:
        if MARKER in path.read_text(encoding="utf-8"):
            path.unlink()
    except OSError:
        return


def ensure() -> None:
    """Bring the login entry in line with the setting. Called at app start.

    Enabled by default on a fresh install: the whole feature set assumes the
    app is up when the day starts. A stored ``0`` removes the entry again, so
    the settings switch is the one source of truth.
    """
    if not is_supported():
        return
    wanted = (settings.get(SETTING_KEY) or DEFAULT) != "0"
    if wanted:
        enable()
    else:
        disable()
