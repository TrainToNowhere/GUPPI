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


QUOTED_PATH = re.compile(r"""(?P<q>['"])(?P<path>[\w./~-]*\w\.[A-Za-z]\w{0,5})(?P=q)""")
ASSIGNED_PATH = re.compile(r"""\b(?P<name>\w+)\s*=\s*(?:Path\()?(?P<q>['"])(?P<path>[\w./~-]*\w\.[A-Za-z]\w{0,5})(?P=q)""")
WRITING_CALL = re.compile(
    r"""open\(\s*(?P<arg>[^,()]+)\s*,\s*['"][wax]"""
    r"""|(?:Path\(\s*)?(?P<obj>['"][^'"]+['"]|\w+)\)?\.write_(?:text|bytes)\("""
    r"""|writeFileSync\(\s*(?P<js>[^,()]+)""")
SHELL_WRITES = [
    re.compile(r"\bsed\s+(?:-\w+\s+)*-i\S*\s+(?:-e\s+)?(?:'[^']*'|\"[^\"]*\"|\S+)\s+(?P<files>[^|;&<>\n]+)"),
    re.compile(r"\btee\s+(?:-a\s+)?(?P<files>[^|;&<>\n]+)"),
    re.compile(r"\bgit\s+(?:checkout|restore)\b[^|;&\n]*?--\s+(?P<files>[^|;&<>\n]+)"),
    re.compile(r"(?<![\d&<>=-])>>?\s*(?P<files>[^\s|;&<>]+)"),
]
# cp/mv/install: the last argument is the target — a file, or a directory the sources land in.
COPY = re.compile(r"\b(?:cp|mv|install)\s+(?P<args>[^|;&<>\n]+)")
# A heredoc opens with << and a word (quoted or not); `<<<` is a here-string and `1 << 3` a shift.
HEREDOC = re.compile(r"(?<!<)<<-?\s*(?P<q>['\"]?)(?P<word>[A-Za-z_]\w*)(?P=q)(?!<)")
# Only an interpreter's heredoc is code; `cat > file <<'E'` writes text, whatever the text says.
INTERPRETER = re.compile(r"(?:^|[\s/])(?:python[\d.]*|node)\b")


def _split(command: str) -> tuple[str, list[str]]:
    """The shell lines of a command and the bodies of its interpreter heredocs.

    The line that opens a heredoc is shell (`cat <<'EOF' > file` redirects there),
    its body runs up to the line holding only the word, and what follows is shell
    again — the first version read everything after the first << as code (review
    2026-11-25)."""
    lines = command.split("\n")
    shell: list[str] = []
    code: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        shell.append(line)
        index += 1
        for marker in HEREDOC.finditer(line):
            body = []
            while index < len(lines) and lines[index].strip() != marker.group("word"):
                body.append(lines[index])
                index += 1
            index += 1  # the terminator
            if INTERPRETER.search(line[: marker.start()]):
                code.append("\n".join(body))
    return "\n".join(shell), code


def _copied(shell: str) -> set[str]:
    found = set()
    for match in COPY.finditer(shell):
        words = [word for word in match.group("args").split() if not word.startswith("-")]
        if len(words) < 2:
            continue
        *sources, target = words
        if FILE_WORD.fullmatch(target):
            found.add(target)
        else:  # a directory: each source keeps its name there
            found.update(f"{target.rstrip('/')}/{os.path.basename(source)}" for source in sources
                         if FILE_WORD.fullmatch(source))
    return found


def written_files(command: str) -> list[str]:
    """The files a shell command writes — not the ones it only mentions (E66).

    Measured over 23 earlier sessions: of the commands naming a guarded file, about 94 % only read it or wrote
    another file whose text names it (a journal entry about parse_items.txt). A reminder at each of those is a false
    mark, and a mark that is wrong most of the time teaches to skip the right one too.

    Named limit: code given inline (`python3 -c "open(…, 'w')"`, `node -e`) is not read — 0 such writes to a guarded
    file in those 23 sessions; my edits through the shell are heredocs.
    """
    shell, bodies = _split(command)
    found: set[str] = _copied(shell)
    for pattern in SHELL_WRITES:
        for match in pattern.finditer(shell):
            found.update(word for word in match.group("files").split() if FILE_WORD.fullmatch(word))
    for code in bodies:
        assignments = [(m.start(), m.group("name"), m.group("path")) for m in ASSIGNED_PATH.finditer(code)]
        unresolved = False
        for match in WRITING_CALL.finditer(code):
            target = (match.group("arg") or match.group("obj") or match.group("js") or "").strip()
            quoted = QUOTED_PATH.fullmatch(target)
            # `p` is often reused for one file after another: the value it holds is the last one set before the call.
            bound = [path for start, name, path in assignments if name == target and start < match.start()]
            if quoted:
                found.add(quoted.group("path"))
            elif bound:
                found.add(bound[-1])
            elif re.fullmatch(r"[A-Za-z_]\w*", target):
                unresolved = True  # a parameter (`def prepend(path, …)`): which file is not ours to guess
        if unresolved:
            found.update(m.group("path") for m in QUOTED_PATH.finditer(code))
    return sorted(path for path in found if path != "/dev/null")


def files_of(event: dict) -> list[str]:
    """The files an Edit/Write names — or, for Bash, the files the command writes.

    Edits through the shell (`cp`, `sed -i`, a Python heredoc) went past a hook that only saw Edit/Write: the
    meeting prompts and parse_items.txt were changed that way on 24.11. without a word from GUPPI (E60). Every file
    a command merely named then spoke up as well — reads included (E66).
    """
    tool_input = event.get("tool_input") or {}
    if tool_input.get("file_path"):
        return [tool_input["file_path"]]
    names = {os.path.basename(path) for path in written_files(tool_input.get("command") or "")}
    # At most a handful: one request each, and a hook must stay quick.
    return sorted(name for name in names if name and not name.startswith("."))[:MAX_FILES]


# Cues that guard only some functions of their file (E150): cue id -> the top-level functions it is about.
SCOPES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cue_scopes.json")
TOP_LEVEL = re.compile(r"^(?:async\s+)?def\s+(\w+)")


def _scopes() -> dict:
    try:
        with open(SCOPES_FILE, encoding="utf-8") as handle:
            return {str(key): set(value) for key, value in json.load(handle).items()}
    except (OSError, ValueError):
        return {}


def in_scope(event: dict, path: str, functions: set) -> bool:
    """Whether a scoped cue concerns this change. Quiet only when the edit provably lies in other functions.

    An Edit is placed in the file: every line it covers belongs to the top-level `def` above it. A line at module
    level, a text not found, a whole-file Write or a shell command: the cue speaks, as before. A reminder that
    stays quiet wrongly costs more than one too many.
    """
    tool_input = event.get("tool_input") or {}
    old = tool_input.get("old_string")
    if event.get("tool_name") != "Edit" or not old:
        return True
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return True
    start = text.find(old)
    if start < 0:
        return True
    lines = text.split("\n")
    first = text.count("\n", 0, start)
    last = first + old.count("\n")
    touched = set()
    for number in range(first, last + 1):
        owner = None
        for line in reversed(lines[: number + 1]):
            if line and not line[0].isspace():
                match = TOP_LEVEL.match(line)
                owner = match.group(1) if match else None
                break
        touched.add(owner)
    return None in touched or bool(touched & functions)


def main() -> None:
    try:
        event = json.load(sys.stdin)
        paths = files_of(event)
        if not paths:
            return
        base = (os.environ.get("GUPPI_URL") or "http://127.0.0.1:8765").strip().rstrip("/")
        found: dict = {}
        scopes = _scopes()
        for path in paths:
            for cue in reminders(path, base):
                scope = scopes.get(str(cue.get("id")))
                if scope and not in_scope(event, path, scope):
                    continue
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
