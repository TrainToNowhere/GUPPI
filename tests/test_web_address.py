"""The frontend's address: a fixed port, so a bookmark survives a restart; the
start opens the app in the browser — and a second start opens the running one."""

from __future__ import annotations

import socket

import pytest

from guppi.web import main


class _Lock:
    def __init__(self, held: bool) -> None:
        self.held = held

    def acquire(self) -> bool:
        return not self.held


@pytest.fixture
def opened(monkeypatch):
    urls: list[str] = []
    monkeypatch.setattr(main.webbrowser, "open", urls.append)
    return urls


def test_a_second_start_names_the_running_address(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    (tmp_path / "web.url").write_text("http://127.0.0.1:41234/", encoding="utf-8")
    monkeypatch.setattr(main, "_wait_for_server", lambda url, timeout=8.0: url == "http://127.0.0.1:41234/api/health")

    assert main._running_url() == "http://127.0.0.1:41234/"


def test_a_stale_address_is_not_named(tmp_path, monkeypatch):
    """An address left behind by a crashed start must not send anyone there."""
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    (tmp_path / "web.url").write_text("http://127.0.0.1:41234/", encoding="utf-8")
    monkeypatch.setattr(main, "_wait_for_server", lambda url, timeout=8.0: False)

    assert main._running_url() == ""


def test_without_a_recorded_address_there_is_none(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))

    assert main._running_url() == ""


def test_a_second_start_opens_the_running_app(tmp_path, monkeypatch, opened):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(main, "WorkerLock", lambda path: _Lock(held=True))
    monkeypatch.setattr(main, "_running_url", lambda: "http://127.0.0.1:8765/")

    main.run()

    assert opened == ["http://127.0.0.1:8765/"]


def test_a_taken_port_stops_the_start(tmp_path, monkeypatch, opened, capsys):
    """Another port would break the bookmark, so the start says so and stops."""
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(main, "WorkerLock", lambda path: _Lock(held=False))
    monkeypatch.setattr(main, "init_app", lambda: pytest.fail("the app must not start"))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        main.run(port=port)

    assert opened == []
    assert f"Port {port} is taken" in capsys.readouterr().out

