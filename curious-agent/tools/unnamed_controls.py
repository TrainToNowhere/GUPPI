#!/usr/bin/env python3
"""E110: which buttons would a screen reader announce without a name?

    python3 curious-agent/tools/unnamed_controls.py [--list]

Scans webui/src/**/*.vue for <button> elements whose content is only an icon (an <Icon …/>, an <svg>, or nothing
but whitespace and comments) and that carry none of aria-label, :aria-label, aria-labelledby, title, :title. A
visible text, a {{ … }} interpolation or a <slot> counts as a name. Prints the count per file (and each spot with
--list). Static and approximate on purpose: it finds candidates, the browser's accessibility tree is the judge.
Standard library only.
"""
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "webui/src"
BUTTON = re.compile(r"<button\b([^>]*)>(.*?)</button>", re.S)
NAMED = re.compile(r"(?<![\w-])(:?aria-label|aria-labelledby|:?title|v-tooltip)\s*=")
ICON_ONLY = re.compile(r"^(\s|<!--.*?-->|<(Icon|AppIcon|svg)\b.*?(/>|</svg>))*$", re.S)


def scan() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for path in sorted(SRC.rglob("*.vue")):
        text = path.read_text(encoding="utf-8")
        # <script setup> often comes first: the template is what lies between the tags.
        start, end = text.find("<template"), text.rfind("</template>")
        template = text[start:end] if 0 <= start < end else ""
        for match in BUTTON.finditer(template):
            attrs, body = match.group(1), match.group(2)
            if NAMED.search(attrs) or "{{" in body or "<slot" in body:
                continue
            if ICON_ONLY.match(body):
                line = text.count("\n", 0, start + match.start()) + 1
                found.setdefault(str(path.relative_to(SRC)), []).append(line)
    return found


def main() -> int:
    found = scan()
    total = sum(len(lines) for lines in found.values())
    for name, lines in found.items():
        print(f"{len(lines):>3}  {name}" + (f"  lines {', '.join(map(str, lines))}" if "--list" in sys.argv else ""))
    print(f"{total} icon-only buttons without a name")
    return 0


if __name__ == "__main__":
    sys.exit(main())
