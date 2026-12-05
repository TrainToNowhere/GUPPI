"""The Android start loads the wheels' C libraries before anything imports them (tasks 1636, 1674).

The test does not need a phone: it gives the loader a fake requirements folder and watches which libraries it asks for,
in which order, and that a build without one of them still starts.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

BOOT = Path(__file__).resolve().parents[1] / "android" / "app" / "src" / "main" / "python" / "android_boot.py"


@pytest.fixture
def boot():
    spec = importlib.util.spec_from_file_location("android_boot_under_test", BOOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _requirements(tmp_path: Path, *names: str) -> Path:
    """A folder shaped like the phone's: the wheels' libraries under opt/lib."""
    root = tmp_path / "requirements"
    (root / "numpy").mkdir(parents=True)
    (root / "opt" / "lib").mkdir(parents=True)
    for name in names:
        (root / "opt" / "lib" / name).write_bytes(b"")
    return root


def _fake_find_spec(root: Path):
    def find_spec(name):
        if name != "numpy":
            return None
        spec = importlib.util.spec_from_loader(name, loader=None, is_package=True)
        spec.submodule_search_locations = [str(root / name)]
        return spec

    return find_spec


def test_the_lxml_libraries_are_loaded_in_dependency_order(tmp_path, boot, monkeypatch):
    # libxslt reads libxml2, libexslt reads libxslt: a preload in the wrong order leaves the soname unresolved.
    root = _requirements(tmp_path, "libc++_shared.so", "libxml2.so", "libxslt.so", "libexslt.so")
    monkeypatch.setattr(importlib.util, "find_spec", _fake_find_spec(root))
    loaded: list[str] = []

    import ctypes

    monkeypatch.setattr(ctypes, "CDLL", lambda path, mode=0: loaded.append(Path(path).name) or object())

    boot._preload_shared_libs()

    assert loaded == ["libc++_shared.so", "libxml2.so", "libxslt.so", "libexslt.so"]


def test_a_library_a_build_does_not_bring_is_skipped(tmp_path, boot, monkeypatch):
    root = _requirements(tmp_path, "libc++_shared.so")
    monkeypatch.setattr(importlib.util, "find_spec", _fake_find_spec(root))
    loaded: list[str] = []

    import ctypes

    monkeypatch.setattr(ctypes, "CDLL", lambda path, mode=0: loaded.append(Path(path).name) or object())

    boot._preload_shared_libs()

    assert loaded == ["libc++_shared.so"]  # the older build without flet-libxml2/libxslt starts as before


def test_without_a_requirements_folder_nothing_is_attempted(boot, monkeypatch, capsys):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    called: list[str] = []
    import ctypes

    monkeypatch.setattr(ctypes, "CDLL", lambda path, mode=0: called.append(path))

    boot._preload_shared_libs()

    assert called == []
    assert "nothing preloaded" in capsys.readouterr().out


def test_start_preloads_before_the_thread_starts(boot, monkeypatch, tmp_path):
    order: list[str] = []
    # The real os.environ is written here; monkeypatch puts both values back afterwards.
    monkeypatch.setenv("GUPPI_DATA_DIR", "before")
    monkeypatch.setenv("GUPPI_ACCESS_TOKEN", "before")
    monkeypatch.setattr(boot, "_preload_shared_libs", lambda: order.append("libraries"))
    monkeypatch.setattr(boot, "_run", lambda: order.append("backend"))
    monkeypatch.setattr(boot.threading, "Thread", lambda target, **kw: type("T", (), {"start": lambda self: target()})())

    boot.start(str(tmp_path / "files"), "token")

    assert order == ["libraries", "backend"]
    assert boot.os.environ["GUPPI_DATA_DIR"] == str(tmp_path / "files" / "guppi")
    assert boot.os.environ["GUPPI_ACCESS_TOKEN"] == "token"
