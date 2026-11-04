"""Where the app keeps its data — and how a probe stays out of it.

A smoke test that writes one setting is enough to change what the user had; the
override exists so an experiment runs on a throwaway copy.
"""

from __future__ import annotations

from mindunload import paths


def test_the_data_dir_can_be_pointed_somewhere_else(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDUNLOAD_DATA_DIR", str(tmp_path / "anderswo"))

    assert paths.data_dir() == tmp_path / "anderswo"


def test_the_database_follows_the_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDUNLOAD_DATA_DIR", str(tmp_path / "anderswo"))

    assert paths.db_path() == tmp_path / "anderswo" / "mindunload.db"


def test_without_the_override_it_is_where_the_app_keeps_it(monkeypatch):
    monkeypatch.delenv("MINDUNLOAD_DATA_DIR", raising=False)

    assert paths.data_dir().name == paths.APP_NAME


def test_the_folder_is_created(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDUNLOAD_DATA_DIR", str(tmp_path / "neu" / "tief"))

    assert paths.data_dir().is_dir()
