#!/usr/bin/env python3
"""E109: is the text of nacht-sand readable? WCAG 2.x contrast of the theme's text colours on the surfaces they sit on.

    python3 curious-agent/tools/contrast.py

Reads the hex and oklch() tokens of webui/src/css/tokens.css (no browser, no data of the user), converts oklch to
sRGB (Björn Ottosson's OKLab matrices), and prints the ratio of every text token on every surface token with the
WCAG verdict: 4.5 for body text (AA), 3.0 for large or bold text and for icons/borders that carry meaning.
Standard library only.
"""
import re
import sys
from pathlib import Path

TOKENS = Path(__file__).resolve().parents[2] / "webui/src/css/tokens.css"


def tokens() -> dict[str, str]:
    found: dict[str, str] = {}
    css = re.sub(r"/\*.*?\*/", "", TOKENS.read_text(), flags=re.S)  # a comment once named "--tile-lc: solid: …"
    for name, value in re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", css):
        found.setdefault(name, value.strip())
    return found


def resolve(value: str, table: dict[str, str], depth: int = 0) -> str:
    if depth > 10:
        return value
    return re.sub(r"var\((--[a-z0-9-]+)\)", lambda m: resolve(table.get(m.group(1), m.group(0)), table, depth + 1), value)


def oklch_to_srgb(l: float, c: float, h: float) -> tuple[float, float, float]:
    import math

    a, b = c * math.cos(math.radians(h)), c * math.sin(math.radians(h))
    l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (l - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
           -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
           -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_)
    return tuple(min(1.0, max(0.0, v)) for v in rgb)  # linear sRGB


def linear(value: str) -> tuple[float, float, float] | None:
    value = value.strip()
    if value.startswith("#") and len(value) == 7:
        channels = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    match = re.fullmatch(r"oklch\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\)", value)
    if match:
        return oklch_to_srgb(*map(float, match.groups()))
    return None


def luminance(rgb) -> float:
    r, g, b = rgb
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg, bg) -> float:
    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


# Which colour sits on which surface (read from the CSS: light panels carry --ui-*, the dark window --bg-*).
PAIRS = {
    "light panel": (["--ui-text", "--ui-muted", "--ui-faint", "--ui-accent-text", "--ui-accent", "--ui-danger",
                     "--ui-warning", "--data-2", "--data-3"],
                    ["--ui-panel", "--ui-raise", "--ui-hover", "--ui-focus", "--ui-chip", "--ui-seg"]),
    "dark window": (["--bg-text", "--bg-muted"], ["--ui-bg", "--bg-raise", "--bg-hover", "--bg-chip"]),
    "on accent": (["--ui-on-accent"], ["--ui-accent"]),
    # #1520: a category's stripe in a calendar row — a graphic, not text: 3:1 suffices (WCAG 1.4.11).
    "stripes on a day card": ([f"--appt-{key}" for key in ("red", "orange", "ochre", "green", "teal", "blue",
                                                             "violet", "pink")],
                              ["--ui-panel", "--ui-hover", "--ui-focus"]),
}
GRAPHIC = {"stripes on a day card"}


def main() -> int:
    table = tokens()
    worst = []
    for group, (fgs, bgs) in PAIRS.items():
        print(f"{group}:")
        for fg in fgs:
            cells = []
            for bg in bgs:
                f, b = linear(resolve(table.get(fg, ""), table)), linear(resolve(table.get(bg, ""), table))
                if f is None or b is None:
                    cells.append(f"{bg[2:]}=?")
                    continue
                r = ratio(f, b)
                if group in GRAPHIC:
                    mark = "" if r >= 3 else " FAIL"
                else:
                    mark = "" if r >= 4.5 else (" (large only)" if r >= 3 else " FAIL")
                cells.append(f"{bg[2:]} {r:.2f}{mark}")
                worst.append((r, fg, bg))
            print(f"  {fg[2:]:<16} " + " | ".join(cells))
    # Soft grounds: color-mix(in oklab, <hue> 13%, transparent) over the panel, as the calendar's holiday rows draw
    # them (E119). Mixed here in linear sRGB — close enough at 13 % for a verdict, not exact to the last digit.
    print("soft grounds (13 % over ui-panel):")
    panel = linear(resolve(table.get("--ui-panel", ""), table))
    for hue in ("--data-4", "--data-1"):
        tint = linear(resolve(table.get(hue, ""), table))
        if tint is None or panel is None:
            print(f"  {hue[2:]}=?")
            continue
        ground = tuple(0.13 * t + 0.87 * p for t, p in zip(tint, panel))
        cells = []
        for fg in ("--ui-text", "--ui-muted"):
            r = ratio(linear(resolve(table.get(fg, ""), table)), ground)
            mark = "" if r >= 4.5 else (" (large only)" if r >= 3 else " FAIL")
            cells.append(f"{fg[2:]} {r:.2f}{mark}")
            worst.append((r, fg, f"{hue} soft"))
        bar = ratio(tint, panel)
        cells.append(f"bar on panel {bar:.2f}{'' if bar >= 3 else ' FAIL'}")
        print(f"  {hue[2:]:<16} " + " | ".join(cells))
    below = [w for w in worst if w[0] < 4.5]
    print(f"\n{len(below)} of {len(worst)} pairs below 4.5 (AA body text), {sum(w[0] < 3 for w in worst)} below 3.0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
