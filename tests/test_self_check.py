"""Lot's self check says no where it should — review 2026-11-25 (curious-agent/tools/self_check.py).

The tool lives outside the package (standard library only), so it is loaded by path.
"""

import importlib.util
import io
import urllib.error
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "self_check", Path(__file__).resolve().parents[1] / "curious-agent" / "tools" / "self_check.py"
)
self_check = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(self_check)


def _root(tmp_path: Path, readme: str = "", tool: str = "") -> Path:
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "README.md").write_text(readme)
    if tool:
        (tmp_path / "tools" / "probe.py").write_text(tool)
    return tmp_path


TABLE = "## Corpora\n\n| Tool | Guards | Re-run when |\n|---|---|---|\n| `x.py` | y | `parse_items.txt` changes |\n"


def test_an_app_that_answers_with_an_error_fails_the_cue_check(tmp_path, monkeypatch):
    def error(url, timeout=None):
        raise urllib.error.HTTPError(url, 500, "boom", {}, io.BytesIO(b""))

    monkeypatch.setattr(self_check.urllib.request, "urlopen", error)

    ok, details = self_check.cued(_root(tmp_path, TABLE))

    assert ok is False and "500" in details[0]


def test_an_unreadable_answer_fails_the_cue_check_instead_of_crashing(tmp_path, monkeypatch):
    class Body(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    monkeypatch.setattr(self_check.urllib.request, "urlopen", lambda url, timeout=None: Body(b"<html>"))

    ok, details = self_check.cued(_root(tmp_path, TABLE))

    assert ok is False and "unreadable" in details[0]


def test_an_app_that_does_not_answer_skips_the_cue_check(tmp_path, monkeypatch):
    def refused(url, timeout=None):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(self_check.urllib.request, "urlopen", refused)

    ok, _ = self_check.cued(_root(tmp_path, TABLE))

    assert ok is self_check.SKIPPED


def test_a_connect_imported_by_name_is_checked_too(tmp_path):
    tool = "from sqlite3 import connect\nconnect('x.db')\nconnect('file:y?mode=ro', uri=True)\n"

    ok, details = self_check.read_only(_root(tmp_path, tool=tool))

    assert ok is False
    assert len(details) == 1 and "x.db" in details[0]


def _settings(tmp_path: Path, hooks: dict | None) -> Path:
    root = tmp_path / "curious-agent"
    root.mkdir()
    if hooks is not None:
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / "settings.json").write_text(__import__("json").dumps({"hooks": hooks}))
    return root


def _hook(command: str) -> list:
    return [{"hooks": [{"type": "command", "command": command}]}]


ALL_HOOKS = {
    "SessionStart": _hook("python3 tools/pulse.py; python3 tools/self_check.py --brief"),
    "PreToolUse": _hook("python3 tools/cue_hook.py"),
    "Stop": _hook("python3 tools/keep_going.py"),
}


def test_a_missing_settings_file_fails_the_hook_check(tmp_path):
    ok, details = self_check.hooks_installed(_settings(tmp_path, None))

    assert ok is False and "settings.json" in details[0]


def test_a_missing_hook_is_named(tmp_path):
    hooks = dict(ALL_HOOKS, Stop=[])

    ok, details = self_check.hooks_installed(_settings(tmp_path, hooks))

    assert ok is False and details == ["no Stop hook runs keep_going.py"]


def test_all_hooks_in_place_hold(tmp_path):
    ok, _ = self_check.hooks_installed(_settings(tmp_path, ALL_HOOKS))

    assert ok is True
