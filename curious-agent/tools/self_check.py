#!/usr/bin/env python3
"""Hold me to my word — the rules of identity.md that a machine can check, checked (E65).

Taken from another Bob (~/CuriousAgents, his session 2): "A lesson I write down I do not follow reliably. A lesson I
turn into an error follows itself." My identity.md holds some twenty rules and nothing checked any of them; E18
already caught me breaking one in a file where I had forgotten it. So the ones that can be checked are checked here,
and the check is allowed to say no.

    python3 curious-agent/tools/self_check.py          # exit 0: every check holds; exit 1: at least one says no
    python3 curious-agent/tools/self_check.py --brief  # one line when all hold, else only the ones that say no

What this cannot check is listed at the end of every run, so a green run does not pass for more than it is.
Standard library only.
"""
import ast
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOURNAL = "journal/experiments.md"
HEADING = re.compile(r"^## \S+ — E(\d+)\b")

UNCHECKED = [
    "tools print counts only, never a title or sentence of the user (needs a reader, not a regex)",
    "an undo restores the observable state exactly (lives in the app's tests, one per undo)",
    "held-out sentences are written before the rule and run once",
    "decisions of the user are walls",
]


def read_only(root: Path) -> tuple[bool, list[str]]:
    """Real data is read only: every sqlite3.connect in a tool opens the database with mode=ro."""
    calls, offenders = 0, []
    for tool in sorted((root / "tools").glob("*.py")):
        source = tool.read_text()
        tree = ast.parse(source)
        # `from sqlite3 import connect [as open_db]` names the same call (review 2026-11-25).
        imported = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                    and node.module == "sqlite3" for alias in node.names if alias.name == "connect"}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            by_module = (isinstance(node.func, ast.Attribute) and node.func.attr == "connect"
                         and isinstance(node.func.value, ast.Name) and node.func.value.id == "sqlite3")
            by_name = isinstance(node.func, ast.Name) and node.func.id in imported
            if not (by_module or by_name):
                continue
            calls += 1
            if "mode=ro" not in ast.get_source_segment(source, node):
                offenders.append(f"{tool.name}:{node.lineno}  {ast.get_source_segment(source, node)}")
    if not calls:
        return False, ["no sqlite3.connect found — the check did not take place"]
    return not offenders, offenders or [f"{calls} connects, all mode=ro"]


def register(root: Path) -> tuple[bool, list[str]]:
    """Every tool is in the register, so the next session finds it instead of rebuilding it."""
    readme = (root / "tools" / "README.md").read_text()
    tools = sorted(p.name for p in (root / "tools").glob("*.py"))
    missing = [name for name in tools if name not in readme]
    return not missing, [f"not in tools/README.md: {name}" for name in missing] or [f"{len(tools)} tools, all listed"]


def entries(text: str) -> dict[int, str]:
    """Each experiment's text, from its heading to the next heading of any kind."""
    out: dict[int, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            match = HEADING.match(line)
            current = int(match.group(1)) if match else None
            if current is not None:
                out.setdefault(current, [])
        if current is not None:
            out[current].append(line)
    return {number: "\n".join(lines).rstrip() for number, lines in out.items()}


def numbering(root: Path) -> tuple[bool, list[str]]:
    """Experiments are numbered once and without gaps."""
    lines = (root / JOURNAL).read_text().splitlines()
    numbers = [int(match.group(1)) for match in map(HEADING.match, lines) if match]
    twice = sorted({n for n in numbers if numbers.count(n) > 1})
    gaps = sorted(set(range(1, max(numbers, default=0) + 1)) - set(numbers))
    problems = [f"E{n} twice" for n in twice] + [f"E{n} missing" for n in gaps]
    return not problems, problems or [f"E1–E{max(numbers)} once each"]


SEALS = "journal/sealed.json"


def closed_entries(root: Path) -> tuple[bool | None, list[str]]:
    """The journal grows, it is not smoothed: once a newer experiment follows, an entry keeps its text.

    `curious-agent/` stays out of git (the user, 2026-12-09), so the check keeps its own memory: every closed entry
    (one that has a successor) is sealed with a hash in `journal/sealed.json` the first time a check sees it, and
    every later check compares against that seal. An entry that is gone or differs says no.
    """
    now = entries((root / JOURNAL).read_text())
    seal_file = root / SEALS
    sealed: dict[str, str] = json.loads(seal_file.read_text()) if seal_file.exists() else {}
    digest = lambda text: hashlib.sha256(text.encode()).hexdigest()  # noqa: E731
    problems = [f"E{n} differs from its sealed text" if n in now else f"E{n} is gone"
                for n in sorted(int(key) for key in sealed)
                if n not in now or digest(now[n]) != sealed[str(n)]]
    if problems:
        return False, problems  # the seals stay as they were: the old text is the truth
    closed = {str(n): digest(text) for n, text in now.items() if n + 1 in now}
    fresh = sorted(int(key) for key in closed.keys() - sealed.keys())
    if fresh:
        seal_file.write_text(json.dumps({**sealed, **closed}, indent=0, sort_keys=True) + "\n")
    if not sealed:
        return SKIPPED, [f"no seals yet — {len(fresh)} closed entries sealed now, compared from the next check on"]
    return True, [f"{len(sealed)} sealed entries unchanged" + (f"; sealed now: E{', E'.join(map(str, fresh))}"
                                                              if fresh else "")]


SKIPPED = None  # a check that could not run: neither yes nor no


def guarded_files(readme: str) -> list[str]:
    """The files the corpus table's last column names in backticks — what a corpus must be re-run after."""
    section = readme.split("## Corpora", 1)[-1].split("\n## ", 1)[0]
    found = []
    for row in section.splitlines():
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0].startswith("`"):
            found += [name for name in re.findall(r"`([^`]+\.\w+)`", cells[-1]) if name not in found]
    return found


def cued(root: Path) -> tuple[bool | None, list[str]]:
    """Every guarded file has an open cue, so GUPPI speaks up when an edit writes it (E66).

    Asks the running app; without it the check is skipped — said as such, because a no at every waking while the
    app is closed would be a false mark of its own.
    """
    files = guarded_files((root / "tools" / "README.md").read_text())
    if not files:
        return False, ["no guarded file in the corpus table — the check did not take place"]
    base = (os.environ.get("GUPPI_URL") or "http://127.0.0.1:8765").strip().rstrip("/")
    missing = []
    try:
        for name in files:
            url = f"{base}/api/cues?{urllib.parse.urlencode({'text': name})}"
            with urllib.request.urlopen(url, timeout=1.5) as response:
                if not json.load(response).get("cues"):
                    missing.append(name)
    except urllib.error.HTTPError as error:
        # The app answered, wrongly: that is a no, not a skip (review 2026-11-25).
        return False, [f"GUPPI answered HTTP {error.code} at {base}/api/cues"]
    except (ValueError, AttributeError):
        return False, [f"unreadable answer from {base}/api/cues"]
    except OSError:
        return SKIPPED, [f"GUPPI not reachable at {base}"]
    return not missing, [f"no open cue for {name}" for name in missing] or [f"{len(files)} guarded files, each cued"]


# Event → the tool its hook must run. `.claude/settings.json` is gitignored, so nothing else notices when it goes:
# on 2026-12-02 it was missing, and the cue hook and the pulse at waking had been silent for an unknown time.
HOOKS = {"SessionStart": "pulse.py", "PreToolUse": "cue_hook.py", "Stop": "keep_going.py"}


def hooks_installed(root: Path) -> tuple[bool, list[str]]:
    """My hooks are installed: the pulse at waking, the cues before an edit, the order to keep going."""
    path = root.parent / ".claude" / "settings.json"
    try:
        hooks = json.loads(path.read_text()).get("hooks") or {}
    except OSError:
        return False, [f"no {path.relative_to(root.parent)} — restore it from tools/README.md"]
    except ValueError:
        return False, [f"{path.relative_to(root.parent)} is no valid JSON"]
    missing = []
    for event, tool in HOOKS.items():
        commands = [hook.get("command", "") for group in hooks.get(event) or [] for hook in group.get("hooks") or []]
        if not any(tool in command for command in commands):
            missing.append(f"no {event} hook runs {tool}")
    return not missing, missing or [f"{len(HOOKS)} hooks in place"]


CHECKS = [
    ("Real data is read only", read_only),
    ("Every tool is in the register", register),
    ("Experiments numbered once, no gaps", numbering),
    ("Closed journal entries are never edited", closed_entries),
    ("Every guarded file has a cue", cued),
    ("My hooks are installed", hooks_installed),
]


def main(root: Path = ROOT, brief: bool = False) -> int:
    results = [(title, *check(root)) for title, check in CHECKS]
    failed = [r for r in results if r[1] is False]
    if brief and not failed:
        held = [title.lower() for title, ok, _ in results if ok]
        skipped = [title.lower() for title, ok, _ in results if ok is SKIPPED]
        print(f"self check: {len(held)} of {len(results)} hold ({', '.join(held)})"
              + (f"; skipped: {', '.join(skipped)}" if skipped else ""))
        return 0
    for number, (title, ok, details) in enumerate(results, 1):
        if brief and ok is not False:
            continue
        print(f"{'yes' if ok else 'NO ' if ok is False else 'skip'}  {number}. {title}")
        for detail in details:
            print(f"       {detail}")
    if not brief:
        print("not checked (identity.md, by hand): " + "; ".join(UNCHECKED))
    return 1 if failed else 0


if __name__ == "__main__":
    arguments = [a for a in sys.argv[1:] if a != "--brief"]
    sys.exit(main(Path(arguments[0]) if arguments else ROOT, brief="--brief" in sys.argv))
