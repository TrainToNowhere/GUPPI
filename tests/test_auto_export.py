"""The automatic export: a dated copy of the database, once a day.

A backup nobody makes is a backup nobody has. What is pinned here is the part
that decides whether it is trustworthy: it runs once a day from the configured
time (and catches up if the app was closed then), it never overwrites yesterday
with half of today, it only deletes copies this app wrote, and it never touches
the disk when no folder is set.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from mindunload.db.models import ItemType
from mindunload.services import items as items_service
from mindunload.services import settings
from mindunload.services import transfer


@pytest.fixture
def folder(tmp_path):
    """A configured backup folder."""
    target = tmp_path / "backups"
    settings.set("export_dir", str(target))
    return target


# --- when it runs -----------------------------------------------------------


def test_nothing_runs_without_a_folder():
    assert transfer.auto_is_due(datetime(2026, 10, 29, 23, 0)) is False
    assert transfer.auto_export(datetime(2026, 10, 29, 23, 0)) is None


def test_nothing_runs_before_the_configured_time(folder):
    assert transfer.auto_is_due(datetime(2026, 10, 29, 19, 59)) is False


def test_the_backup_is_due_from_its_time_on(folder):
    assert transfer.auto_is_due(datetime(2026, 10, 29, 20, 0)) is True


def test_it_runs_once_a_day(folder):
    """Catching up is wanted, a second copy per day is not."""
    transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    assert transfer.auto_is_due(datetime(2026, 10, 29, 23, 0)) is False
    assert transfer.auto_is_due(datetime(2026, 10, 30, 20, 0)) is True


def test_a_missed_backup_is_caught_up(folder):
    """"I opened the app at 22:00" is no reason to have no copy of that day."""
    assert transfer.auto_is_due(datetime(2026, 10, 29, 22, 30)) is True


def test_an_unreadable_time_falls_back_to_the_default(folder):
    settings.set("export_time", "halb acht")

    assert transfer.auto_is_due(datetime(2026, 10, 29, 20, 1)) is True


# --- what it writes --------------------------------------------------------


def test_the_copy_is_the_export_this_app_writes(folder):
    items_service.create(ItemType.TASK, "Angebot kalkulieren")

    target = transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    assert target is not None and target.name == "mindunload-2026-10-29.json"
    payload = json.loads(target.read_text())
    assert payload["app"] == "mindunload"
    assert [item["title"] for item in payload["items"]] == ["Angebot kalkulieren"]


def test_the_folder_is_created_when_it_does_not_exist(folder):
    assert not folder.exists()

    transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    assert folder.is_dir()


def test_no_half_written_file_is_left_behind(folder, monkeypatch):
    """An interrupted backup must not eat yesterday's copy."""

    def explode(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr("pathlib.Path.replace", explode)

    assert transfer.auto_export(datetime(2026, 10, 29, 20, 0)) is None
    assert list(folder.glob("*")) == []  # no .part, no half JSON


# --- keeping the folder tidy ----------------------------------------------


def test_older_copies_are_deleted_and_the_newest_kept(folder):
    settings.set("export_keep", "3")
    folder.mkdir(parents=True)
    for day in range(1, 6):
        (folder / f"mindunload-2026-09-0{day}.json").write_text("{}")

    transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    names = sorted(path.name for path in folder.glob("mindunload-*.json"))
    assert len(names) == 3
    assert names[-1] == "mindunload-2026-10-29.json"  # today's copy survived


def test_zero_keeps_every_copy(folder):
    settings.set("export_keep", "0")
    folder.mkdir(parents=True)
    for day in range(1, 6):
        (folder / f"mindunload-2026-09-0{day}.json").write_text("{}")

    transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    assert len(list(folder.glob("mindunload-*.json"))) == 6


def test_files_this_app_did_not_write_are_left_alone(folder):
    """The folder may be the user's own backup directory."""
    settings.set("export_keep", "1")
    folder.mkdir(parents=True)
    (folder / "urlaubsbilder.json").write_text("{}")
    (folder / "mindunload-2026-09-01.json").write_text("{}")

    transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    assert (folder / "urlaubsbilder.json").exists()
    assert not (folder / "mindunload-2026-09-01.json").exists()


def test_an_unreadable_keep_value_does_not_stop_the_backup(folder):
    settings.set("export_keep", "viele")

    assert transfer.auto_export(datetime(2026, 10, 29, 20, 0)) is not None


# --- when it goes wrong ----------------------------------------------------


def test_a_folder_that_cannot_be_written_is_reported_not_raised(tmp_path):
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("I am a file")  # mkdir will fail on this
    settings.set("export_dir", str(blocked))

    assert transfer.auto_export(datetime(2026, 10, 29, 20, 0)) is None
    assert settings.get("export_last_error")


def test_a_failed_backup_waits_for_the_next_day(folder, monkeypatch):
    """A share that is not mounted must be retried tomorrow, not every minute."""
    monkeypatch.setattr(transfer, "export_to_file", lambda *a, **k: (_ for _ in ()).throw(OSError("weg")))
    assert transfer.auto_export(datetime(2026, 10, 29, 20, 0)) is None

    assert transfer.auto_is_due(datetime(2026, 10, 29, 20, 5)) is False
    assert transfer.auto_is_due(datetime(2026, 10, 30, 20, 5)) is True


def test_a_successful_backup_clears_the_error(folder):
    settings.set("export_last_error", "FileNotFoundError: weg")

    transfer.auto_export(datetime(2026, 10, 29, 20, 0))

    assert settings.get("export_last_error") == ""
