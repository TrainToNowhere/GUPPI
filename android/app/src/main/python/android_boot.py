"""Starts GUPPI's backend inside the Android app (called once per process by GuppiService)."""

from __future__ import annotations

import logging
import os
import shutil
import threading
import traceback

log = logging.getLogger("guppi.android")

# The C libraries the wheels bring along, in the order their DT_NEEDED lines ask for (libxslt reads libxml2,
# libexslt reads libxslt). They lie in <requirements>/opt/lib, where the Android linker does not search.
PRELOAD = (
    "libc++_shared.so",  # numpy, Pillow, lxml (task 1636)
    "libxml2.so",  # lxml → ddgs, the Recherche mode (task 1674)
    "libxslt.so",
    "libexslt.so",
)


def start(files_dir: str, token: str) -> None:
    # Every app on the phone can reach 127.0.0.1; the guard answers only this install's token (guard.py).
    os.environ["GUPPI_ACCESS_TOKEN"] = token
    os.environ["GUPPI_DATA_DIR"] = os.path.join(files_dir, "guppi")
    os.makedirs(os.environ["GUPPI_DATA_DIR"], exist_ok=True)
    # The phone transcribes through the cloud now (task 1636); the whisper.cpp model of earlier builds is 60 MB of
    # nothing.
    shutil.rmtree(os.path.join(files_dir, "whisper"), ignore_errors=True)
    _preload_shared_libs()
    threading.Thread(target=_run, name="guppi-main", daemon=True).start()


def _requirements_dir() -> str | None:
    """Where pip put the wheels: any installed package tells the folder, its siblings are next to it."""
    import importlib.util

    for package in ("numpy", "lxml", "platformdirs"):
        spec = importlib.util.find_spec(package)
        if spec is not None and spec.submodule_search_locations:
            return os.path.dirname(list(spec.submodule_search_locations)[0])
    return None


def _preload_shared_libs() -> None:
    """Load the wheels' own C libraries by path, RTLD_GLOBAL, before anything imports them.

    The Flet wheels (flet-libcpp-shared, flet-libxml2, flet-libxslt) put their libraries under
    <requirements>/opt/lib. The Android linker does not look there, and it does not find a library by its soname
    either while it is unknown: numpy failed on libc++_shared.so (task 1636), and the Recherche mode died on
    "library libxslt.so not found" because ddgs imports lxml (task 1674). Loaded once by path and kept, the linker
    resolves the soname afterwards for everyone else.
    """
    import ctypes

    root = _requirements_dir()
    if root is None:
        print("android_boot: no requirements folder, nothing preloaded", flush=True)
        return
    library_dir = os.path.join(root, "opt", "lib")
    for name in PRELOAD:
        path = os.path.join(library_dir, name)
        if not os.path.exists(path):
            continue  # a build whose wheels do not bring this one
        try:
            ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)
        except OSError:
            print(f"android_boot: {name} could not be loaded\n{traceback.format_exc()}", flush=True)


def _run() -> None:
    try:
        from guppi.web import main

        main.run(port=main.DEFAULT_PORT)
    except BaseException:  # noqa: BLE001 — logcat is the only place this can be read
        print("GUPPI backend stopped\n" + traceback.format_exc(), flush=True)
