"""Stop hook: when Lot ends a turn, send it straight back to find its next task.

The user (2026-12-02): "schreibe dir einen hook, der dich nach einem turn direkt wieder startet und damit
beauftragt, dir weitere aufgaben zu suchen. abbruchkriterium wäre, wenn du zwingend unterstützung vom nutzer
brauchst oder einfach keine aufgabe mehr finden kannst."

A turn may end when:
- its last message carries the line `[lot:pause] <reason>`: Lot needs the user, finds no task, or only waits
  for SHORT background work (a finished background task wakes it anyway). During long background work (a bench,
  an index build) Lot works on something else — the user, 2026-12-02: "bei kurzen hintergrundarbeiten stoppen,
  aber bei langen wie jetzt sollst du weiter arbeiten";
- MAX_ROUNDS continuations ran since the user's last own message: a brake against a loop that only talks;
- the file `.claude/lot-autonomous.off` exists: the user's off switch.

Otherwise the hook answers {"decision": "block", "reason": ...} and the reason becomes Lot's next order.
Reads only the hook input and the session transcript; its own state is one small file per session in
~/.cache/guppi-lot/keep-going/.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

MARKER = "[lot:pause]"
MAX_ROUNDS = 25
HEADER = "LOT-WEITER"
STATE_DIR = Path.home() / ".cache/guppi-lot/keep-going"
ORDER = (
    f"{HEADER}: Der Turn ist zu Ende, aber du machst weiter. Such dir selbst die nächste sinnvolle Aufgabe "
    "(state.md, curious-agent/current-interests.md, GUPPI-Kategorie Lot, curious-agent/journal/ideas.md, "
    "offene Prüfungen, Ergebnisse laufender Hintergrundarbeit) und erledige sie. Mauern bleiben Mauern: kein git "
    "außer `git add` (nie .md), kein Docker, kein `make migrate`, echte Daten nur lesend, Downloads und neue "
    "Abhängigkeiten nur mit Ja des Nutzers. Berichte kurz auf Deutsch. Aufhören darfst du nur, indem deine "
    f"Nachricht mit einer Zeile `{MARKER} <Grund>` endet — wenn du zwingend den Nutzer brauchst "
    "(Entscheidung, Erlaubnis, Information), keine sinnvolle Aufgabe mehr findest oder nur auf kurze "
    "Hintergrundarbeit wartest (wenige Minuten). Läuft lange Hintergrundarbeit (ein Bench, ein Index), arbeitest "
    "du in der Zwischenzeit an etwas anderem weiter. (Runde {round} von höchstens {max}.)"
)


def _entries(transcript: str) -> list[dict]:
    out = []
    try:
        with open(transcript, encoding="utf-8") as handle:
            for line in handle:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def _text(entry: dict) -> str:
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict)
                         and part.get("type") == "text")
    return ""


def last_assistant_text(data: dict) -> str:
    if isinstance(data.get("last_assistant_message"), str):
        return data["last_assistant_message"]
    for entry in reversed(_entries(data.get("transcript_path", ""))):
        if entry.get("type") == "assistant":
            text = _text(entry)
            if text.strip():
                return text
    return ""


def last_user_prompt(data: dict) -> str:
    """An id for the user's last own message: a typed prompt, not a tool result or this hook's order."""
    for entry in reversed(_entries(data.get("transcript_path", ""))):
        if entry.get("type") != "user" or entry.get("isMeta"):
            continue
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, str) and HEADER not in content and not content.lstrip().startswith("<"):
            return entry.get("uuid") or entry.get("timestamp") or content[:80]
    return ""


def decide(data: dict, project: Path) -> dict | None:
    """None lets the turn end; a dict is the hook's answer."""
    if (project / ".claude/lot-autonomous.off").exists():
        return None
    if MARKER in last_assistant_text(data):
        return None
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file = STATE_DIR / f"{data.get('session_id') or 'unknown'}.json"
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        state = {}
    prompt = last_user_prompt(data)
    rounds = state.get("rounds", 0) if state.get("prompt") == prompt else 0
    if rounds >= MAX_ROUNDS:
        state_file.write_text(json.dumps({"prompt": prompt, "rounds": rounds}))
        return {"systemMessage": f"Lot: {MAX_ROUNDS} Runden ohne Nachricht von dir – ich halte an."}
    rounds += 1
    state_file.write_text(json.dumps({"prompt": prompt, "rounds": rounds}))
    return {"decision": "block", "reason": ORDER.format(round=rounds, max=MAX_ROUNDS)}


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
    answer = decide(data, project)
    if answer:
        print(json.dumps(answer, ensure_ascii=False))


if __name__ == "__main__":
    main()
