"""#1361: does GUPPI's OCR read structured text only partly — and where are the lines lost?

Invented pages (a table, a list, code, headings, a paragraph) are drawn at real screen sizes and font sizes and
read by the app's own recognizer (`screens._recognizer`). Each known line counts as found when a recognised line
contains it (casefolded, spaces ignored, ≥ 90 % similar). Two stages are counted apart:

    raw    — the lines in the recognizer's result
    layout — the lines in `ocr_layout.from_result` (the text the app actually uses)

so a loss in detection/recognition and a loss in the layout step cannot be confused.

    .venv/bin/python curious-agent/tools/ocr_structure.py [--show]

--show prints the missed lines (invented text, safe to print).
"""
import difflib
import io
import os
import sys
import tempfile

os.environ.setdefault("GUPPI_DATA_DIR", tempfile.mkdtemp(prefix="ocr-structure-"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

HEADING = "Projektstatus Relaunch – Woche 47"
PARAGRAPH = [
    "Die Freigabe für das neue Bestellformular steht noch aus.",
    "Größere Änderungen am Checkout verschieben wir auf Januar.",
]
TABLE = [
    ["Aufgabe", "Verantwortlich", "Fällig", "Status"],
    ["Druckdaten prüfen", "Jonas", "27.11.", "offen"],
    ["Preisliste aktualisieren", "Lisa", "02.12.", "in Arbeit"],
    ["Versandkosten 4,90 €", "Mehmet", "05.12.", "erledigt"],
    ["Rechnung Müller", "Sarah", "09.12.", "offen"],
]
BULLETS = [
    "• Briefing an die Agentur schicken",
    "• Termin mit der Druckerei bestätigen",
    "  – Papierstärke 300 g/m² klären",
    "• Budget: 12.500 € netto",
]
CODE = [
    "def total(items):",
    "    return sum(i.price for i in items)",
    "# TODO: Rabatt ab 10 Stück",
]


THEMES = {
    "light": ((255, 255, 255), (20, 20, 20), (200, 200, 200)),
    "dark": ((30, 30, 30), (225, 225, 225), (90, 90, 90)),
    # Secondary text in a UI: grey on a light grey panel.
    "pale": ((242, 242, 242), (120, 120, 120), (215, 215, 215)),
}


def page(width: int, height: int, scale: float, theme: str) -> tuple[bytes, list[str]]:
    """One screen with every structure on it, and the lines that are on it."""
    bg, fg, rule = THEMES[theme]
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    size = round(14 * scale)
    font, mono, bold = ImageFont.truetype(FONT, size), ImageFont.truetype(MONO, size), ImageFont.truetype(BOLD, round(22 * scale))
    x, y, line = round(40 * scale), round(30 * scale), round(size * 1.6)
    truth: list[str] = []

    draw.text((x, y), HEADING, font=bold, fill=fg)
    truth.append(HEADING)
    y += round(44 * scale)
    for text in PARAGRAPH:
        draw.text((x, y), text, font=font, fill=fg)
        truth.append(text)
        y += line
    y += line

    columns = [0, 260, 440, 540]
    for r, row in enumerate(TABLE):
        for c, cell in enumerate(row):
            draw.text((x + round(columns[c] * scale), y), cell, font=bold if r == 0 else font, fill=fg)
            truth.append(cell)
        y += line
        draw.line((x, y - round(4 * scale), x + round(660 * scale), y - round(4 * scale)), fill=rule)
    y += line

    for text in BULLETS:
        draw.text((x, y), text, font=font, fill=fg)
        truth.append(text.strip(" •–"))
        y += line
    y += line
    for text in CODE:
        # Leading spaces are drawn as an indent: a space is not ink.
        indent = len(text) - len(text.lstrip())
        draw.text((x + round(indent * size * 0.6), y), text.strip(), font=mono, fill=fg)
        truth.append(text.strip())
        y += line

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), truth


def own_lines(lines: list[str], text: str) -> int:
    """How many of the list's and the code's lines start a line of their own in `text`."""
    starts = [norm(line.lstrip(" •·-–*|#>0123456789.)")) for line in text.splitlines()]
    wanted = [b.strip(" •–") for b in BULLETS] + [c.strip() for c in CODE]
    return sum(1 for w in wanted if any(s.startswith(norm(w)[:12]) for s in starts))


def norm(text: str) -> str:
    return "".join(text.casefold().split())


def found(truth: str, lines: list[str]) -> bool:
    want = norm(truth)
    # A table row is compared cell by cell: the fuzzy window reads two characters
    # past the match, and " | Jonas" after a misread cell turned one wrong letter
    # into a lost line — in the layout count only (E88, found by a read-only review).
    lines = [cell for line in lines for cell in ([line] + (line.split(" | ") if " | " in line else []))]
    for line in lines:
        have = norm(line)
        if want in have:
            return True
        matcher = difflib.SequenceMatcher(None, want, have)
        block = matcher.find_longest_match(0, len(want), 0, len(have))
        if block.size and difflib.SequenceMatcher(None, want, have[max(0, block.b - block.a):][: len(want) + 2]).ratio() >= 0.9:
            return True
    return False


def main() -> None:
    import time

    from guppi.services import ocr_layout, ocr_npu, screens

    show = "--show" in sys.argv
    if "--cpu" in sys.argv:  # E74: the same pages without the NPU, for the comparison
        ocr_npu.npu_present = lambda: False
    engine, degraded = screens._recognizer()
    on_npu = isinstance(getattr(engine.text_recognizer, "session", None), ocr_npu.StaticSession)
    print(f"latin model: {not degraded}   reader: {'NPU' if on_npu else 'CPU'}")
    cases = [
        ("1920x1080 14px light", 1920, 1080, 1.0, "light"),
        ("1920x1080 14px dark", 1920, 1080, 1.0, "dark"),
        ("1920x1080 14px pale", 1920, 1080, 1.0, "pale"),
        ("1920x1080 12px light", 1920, 1080, 12 / 14, "light"),
        ("1920x1080 11px light", 1920, 1080, 11 / 14, "light"),
        ("1920x1080 11px pale", 1920, 1080, 11 / 14, "pale"),
        ("3840x2160 28px light", 3840, 2160, 2.0, "light"),
        ("6240x2160 14px light", 6240, 2160, 1.0, "light"),
        ("6240x2160 11px light", 6240, 2160, 11 / 14, "light"),
    ]
    if "--quick" in sys.argv:
        cases = cases[:1]
    if on_npu:
        # Every new shape compiles in the background and the CPU reads meanwhile: read each page once, wait for the
        # compiles, then measure what the NPU reads.
        for _, w, h, scale, theme in cases:
            screens._read(engine, page(w, h, scale, theme)[0])
        for session in (engine.text_detector.infer, engine.text_recognizer.session):
            session.wait(600)
        for _, w, h, scale, theme in cases:  # shapes the first pass only started (a page's later lines)
            screens._read(engine, page(w, h, scale, theme)[0])
        for session in (engine.text_detector.infer, engine.text_recognizer.session):
            session.wait(600)
    for name, w, h, scale, theme in cases:
        png, truth = page(w, h, scale, theme)
        started = time.monotonic()
        result = screens._read(engine, png)
        seconds = time.monotonic() - started
        raw = [str(entry[1]) for entry in (result or [])]
        text = ocr_layout.from_result(result) or ""
        laid = text.splitlines()
        missed_raw = [t for t in truth if not found(t, raw)]
        missed_layout = [t for t in truth if not found(t, laid)]
        print(f"{name:<22} lines {len(truth)}  raw found {len(truth) - len(missed_raw):>2}  "
              f"layout found {len(truth) - len(missed_layout):>2}  "
              f"own line {own_lines(laid, text)}/{len(BULLETS) + len(CODE)}  {seconds:5.2f} s")
        if show:
            print("\n".join("    | " + line for line in laid))
            for t in missed_raw:
                print(f"    raw miss:    {t}")
            for t in missed_layout:
                if t not in missed_raw:
                    print(f"    layout miss: {t}")


if __name__ == "__main__" and "--h3" not in sys.argv:
    main()


# --- H3: windows side by side -------------------------------------------------------------------------------------

SIDEBAR = ["Übersicht", "Projekte", "Kalender", "Berichte", "Einstellungen"]
ARTICLE = [
    "Im Oktober haben wir die Produktion der Visitenkarten auf das neue",
    "Papier umgestellt. Die Rückmeldungen der Kunden waren durchweg gut,",
    "nur bei sehr dunklen Motiven gab es Beschwerden über die Deckung.",
]
MAIL = [
    "Von: Jonas Becker",
    "Betreff: Druckfreigabe Flyer A5",
    "Hallo zusammen, die Daten liegen im Ordner.",
    "Bitte bis Donnerstag freigeben.",
]


def desktop(scale: float = 1.0) -> tuple[bytes, list[list[str]]]:
    """6240x2160: a sidebar and an article on the left screen, a mail on the middle one — the same heights."""
    image = Image.new("RGB", (6240, 2160), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    size = round(14 * scale)
    font = ImageFont.truetype(FONT, size)
    line = round(size * 1.6)
    blocks = []
    # A sidebar's entries stand at their own pitch, the mail a little lower than the article — real windows
    # are not in step (a first version had all three in step, which no desktop is).
    for x, texts, top, pitch in ((40, SIDEBAR, 200, round(line * 1.7)), (300, ARTICLE, 204, line),
                                 (2600, MAIL, 230, round(line * 1.1))):
        y = top
        for text in texts:
            draw.text((x, y), text, font=font, fill=(20, 20, 20))
            y += pitch
        blocks.append(texts)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), blocks


def contiguous(block: list[str], text: str) -> bool:
    """Do the block's lines stand together, in order, with nothing of another block between them?"""
    flat = norm(text)
    joined = norm(" ".join(block))
    return joined in flat


def wide_table() -> tuple[bytes, list[str]]:
    """A ticket list: three columns far apart, rows in step — must stay one table."""
    image = Image.new("RGB", (1920, 1080), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(FONT, 14)
    rows = [("Schlüssel", "Zusammenfassung", "Bearbeiter"), ("WEB-101", "Checkout prüfen", "Jonas"),
            ("WEB-102", "Preisliste anpassen", "Lisa"), ("WEB-103", "Versandkosten", "Mehmet")]
    for r, row in enumerate(rows):
        for x, cell in zip((40, 400, 900), row):
            draw.text((x, 100 + r * 30), cell, font=font, fill=(20, 20, 20))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue(), [" | ".join(row) for row in rows]


def h3() -> None:
    from guppi.services import ocr_layout, screens

    engine, _ = screens._recognizer()
    png, blocks = desktop()
    result = screens._read(engine, png)
    text = ocr_layout.from_result(result) or ""
    for name, block in zip(("sidebar", "article", "mail"), blocks):
        print(f"desktop {name:<8} lines {len(block)}  found {sum(found(t, text.splitlines()) for t in block)}  "
              f"together {contiguous(block, text)}")
    if "--show" in sys.argv:
        print("\n".join("    | " + line for line in text.splitlines()))
    png, rows = wide_table()
    text = ocr_layout.from_result(screens._read(engine, png)) or ""
    print(f"wide table rows kept {sum(1 for row in rows if f'| {row} |' in text)}/{len(rows)}")


if __name__ == "__main__" and "--h3" in sys.argv:
    h3()
