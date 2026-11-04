"""Start MindUnload with the desktop session (Linux XDG autostart).

The app is a background companion: reminders and the morning briefing only
work when it is running. Waiting for the user to click an icon in the morning
is exactly the kind of friction this app is meant to remove, so it registers
itself once under ``~/.config/autostart`` and is then started by the desktop
session like any other login application.

The file is an ordinary ``.desktop`` entry, not a systemd unit: it works in
GNOME, KDE, XFCE and the other freedesktop desktops without root, and it can be
switched off in the app's settings. A marker key (``X-MindUnload-Autostart``)
makes sure the app only ever removes a file it wrote itself.
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

from mindunload.services import settings

SETTING_KEY = "autostart"
DEFAULT = "1"
FILE_NAME = "mindunload.desktop"
MARKER = "X-MindUnload-Autostart=true"


def is_supported() -> bool:
    """Only Linux uses XDG autostart; elsewhere the switch is offered disabled."""
    return sys.platform.startswith("linux")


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
    """
    return [sys.executable, "-m", "mindunload.web.main"]


def _entry() -> str:
    command = " ".join(shlex.quote(part) for part in launch_command())
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        "Name=MindUnload Desktop\n"
        "Comment=Local-first work organizer\n"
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
    """Write (or refresh) the login entry. Returns the file, or None off Linux."""
    if not is_supported():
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
    """Remove the entry — but only the one this app wrote."""
    if not is_supported():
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
