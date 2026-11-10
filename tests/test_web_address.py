"""The frontend's address: the port is chosen on every start, so the start
says where the app is — and a second start can name it as well."""

from __future__ import annotations

from guppi.web import main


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
