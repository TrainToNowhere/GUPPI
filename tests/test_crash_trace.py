"""A native crash leaves a trace where someone reads it (journal E125).

On 2026-12-01 the app died with "double free or corruption (out)" two seconds after two
reminders fired at once, and the log held nothing else: a crash in C code skips every
Python handler. `faulthandler` writes the Python stack of every thread — into
crash.log next to the app's own log, because the login entry starts the app without
any redirect and its stderr goes nowhere anyone looks (review of E125).
"""

from __future__ import annotations

import sys

from guppi.web import main as web_main


def test_main_turns_on_the_crash_trace_into_a_file(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(web_main.faulthandler, "enable", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(web_main, "log_path", lambda: tmp_path / "guppi.log")
    monkeypatch.setattr(web_main, "run", lambda debug=False, port=0: None)
    monkeypatch.setattr(sys, "argv", ["guppi"])
    web_main.main()
    assert len(calls) == 1 and calls[0]["all_threads"] is True
    trace = calls[0]["file"]
    assert trace.name == str(tmp_path / "crash.log") and not trace.closed  # kept open for the process
    trace.close()
