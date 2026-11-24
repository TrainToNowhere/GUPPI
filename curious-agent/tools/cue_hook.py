#!/usr/bin/env python3
"""E57: GUPPI speaks up before an agent touches a file — Bob's GUPPI, unasked.

A Claude Code PreToolUse hook for Edit|Write. It reads the hook's JSON from stdin, asks the running GUPPI app which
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
import sys
import urllib.parse
import urllib.request

TIMEOUT_SECONDS = 1.5


def reminders(path: str, base: str) -> list[dict]:
    """The open cues the file's name triggers, or nothing."""
    name = os.path.basename(path)
    url = f"{base}/api/cues?{urllib.parse.urlencode({'text': name})}"
    with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response).get("cues") or []


def main() -> None:
    try:
        event = json.load(sys.stdin)
        path = (event.get("tool_input") or {}).get("file_path") or ""
        if not path:
            return
        base = (os.environ.get("GUPPI_URL") or "http://127.0.0.1:8765").strip().rstrip("/")
        cues = reminders(path, base)
    except Exception:  # noqa: BLE001 — a reminder must never stand in the way of the work
        return
    if not cues:
        return
    lines = [f"- #{cue.get('id')} {cue.get('title')}" for cue in cues]
    note = (f"GUPPI: {os.path.basename(path)} is a cue for {len(cues)} open reminder(s) — before you go on:\n"
            + "\n".join(lines))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))


if __name__ == "__main__":
    main()
    sys.exit(0)
