import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "webui" / "src"
LITERAL = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|\boklch\(")
ALLOWED = {"css/tokens.css"}


def test_no_literal_colours_outside_tokens():
    offenders = []
    for path in SRC.rglob("*"):
        if path.suffix not in {".css", ".vue", ".js"} or path.relative_to(SRC).as_posix() in ALLOWED:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if LITERAL.search(line) and "colour-literal-ok" not in line:
                offenders.append(f"{path.relative_to(SRC)}:{number}: {line.strip()}")
    assert offenders == []
