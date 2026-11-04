"""Log routing — the app's only record of why a background task failed.

A desktop window cannot show a traceback and a launch from an icon leaves
stderr nowhere, so `log.exception(...)` has to reach a file or it reaches
nobody.
"""

import logging

from mindunload.logging_setup import setup_logging


def test_exceptions_land_in_the_file_with_their_traceback(tmp_path):
    path = setup_logging(logging.INFO, tmp_path / "app.log")

    try:
        raise ValueError("bad value(s) in fds_to_keep")
    except ValueError:
        logging.getLogger("mindunload.services.voice").exception("voice capture failed")

    content = path.read_text()
    assert "voice capture failed" in content
    assert "ValueError: bad value(s) in fds_to_keep" in content
    assert "Traceback (most recent call last)" in content


def test_nothing_is_written_to_the_console(tmp_path):
    """Two handlers mean every line twice, and stderr goes where nobody looks."""
    setup_logging(logging.INFO, tmp_path / "app.log")
    handlers = logging.getLogger().handlers

    assert len(handlers) == 1
    assert not isinstance(handlers[0], logging.StreamHandler) or hasattr(handlers[0], "baseFilename")


def test_repeated_setup_does_not_stack_handlers(tmp_path):
    for _ in range(3):
        setup_logging(logging.INFO, tmp_path / "app.log")
    assert len(logging.getLogger().handlers) == 1


def test_third_party_debug_noise_is_suppressed(tmp_path):
    path = setup_logging(logging.DEBUG, tmp_path / "app.log")

    logging.getLogger("httpx").debug("forty lines of HTTP chatter per transcription")
    logging.getLogger("mindunload.services.voice").debug("ours")

    content = path.read_text()
    assert "chatter" not in content
    assert "ours" in content


def test_init_app_sets_up_logging_database_and_language(monkeypatch, tmp_path):
    """Wiring guard: logging first, so a broken migration ends up in the file."""
    from mindunload import bootstrap

    calls: list[str] = []
    monkeypatch.setattr(bootstrap, "setup_logging", lambda level: calls.append("logging") or tmp_path / "app.log")
    monkeypatch.setattr(bootstrap, "init_db", lambda: calls.append("db"))
    monkeypatch.setattr(bootstrap.i18n, "set_language", lambda lang: calls.append(f"lang:{lang}"))

    bootstrap.init_app()

    assert calls[:2] == ["logging", "db"]
    assert calls[2].startswith("lang:")
