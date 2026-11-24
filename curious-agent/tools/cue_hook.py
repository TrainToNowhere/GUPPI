#!/usr/bin/env python3
"""E57: GUPPI speaks up before an agent touches a file — Bob's GUPPI, unasked.

A Claude Code PreToolUse hook for Edit|Write (and, if the matcher includes it, Bash). It reads the hook's JSON from stdin, asks the running GUPPI app which
open reminders wait for this file ("Wenn ich parse_items.txt anfasse, …" — GET /api/cues?text=…) and hands them to
the model as additionalContext. It never blocks, never asks for permission, never fails the edit: no app, no answer,
no reminder, no output — exit 0 in every case.

    {"hooks": {"PreToolUse": [{"matcher": "Edit|Write",
        "hooks": [{"type": "command", "command": "python3 curious-agent/tools/cue_hook.py"}]}]}}

GUPPI_URL as for the MCP server (default http://127.0.0.1:8765). Standard library only: a hook must not need the
project's virtualenv.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

TIMEOUT_SECONDS = 1.5
MAX_FILES = 8


def reminders(path: str, base: str) -> list[dict]:
    """The open cues the file's name triggers, or nothing."""
    name = os.path.basename(path)
    url = f"{base}/api/cues?{urllib.parse.urlencode({'text': name})}"
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response).get("cues") or []


# A word that looks like a file in a shell command: name.ext, perhaps with a path in front.
FILE_WORD = re.compile(r"[\w./-]*\w\.[A-Za-z][\w]{0,5}\b")


def files_of(event: dict) -> list[str]:
    """The files an Edit/Write names — or, for Bash, the file-like words of the command.

    Edits through the shell (`cp`, `sed -i`, a Python heredoc) went past a hook that only saw Edit/Write: the
    meeting prompts and parse_items.txt were changed that way on 24.11. without a word from GUPPI (E60).
    """
    tool_input = event.get("tool_input") or {}
    if tool_input.get("file_path"):
        return [tool_input["file_path"]]
    command = tool_input.get("command") or ""
    names = {os.path.basename(word) for word in FILE_WORD.findall(command)}
    # At most a handful: one request each, and a hook must stay quick.
    return sorted(name for name in names if name and not name.startswith("."))[:MAX_FILES]


def main() -> None:
    try:
        event = json.load(sys.stdin)
        paths = files_of(event)
        if not paths:
            return
        base = (os.environ.get("GUPPI_URL") or "http://127.0.0.1:8765").strip().rstrip("/")
        found: dict = {}
        for path in paths:
            for cue in reminders(path, base):
                found.setdefault(cue.get("id"), (cue, os.path.basename(path)))
    except Exception:  # noqa: BLE001 — a reminder must never stand in the way of the work
        return
    if not found:
        return
    lines = [f"- #{cue.get('id')} {cue.get('title')} (cue: {name})" for cue, name in found.values()]
    note = f"GUPPI: {len(found)} open reminder(s) wait for a file you are touching — before you go on:\n" + "\n".join(lines)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))


if __name__ == "__main__":
    main()
    sys.exit(0)
