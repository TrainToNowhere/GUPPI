"""The OCR benchmark: what the app reads off a picture, and how long it takes.

The comparison behind docs/transcription-model.md. The script builds two
pages — a report with a title, a heading, a paragraph, a table and a figure,
and an application window in the dark theme the app itself uses — and reads
them with the engine the app uses.

    python scripts/benchmark_ocr.py [--images out/dir]

The alternatives (PaddleOCR PP-StructureV3, Surya) cannot run in the app's
environment, so they are measured in their own virtualenvs; the commands and
the numbers are in the documentation.
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from mindunload.services import screens  # noqa: E402

REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def build_pages(target: pathlib.Path) -> list[pathlib.Path]:
    """The two test pages — the same ones the comparison used."""
    from PIL import Image, ImageDraw, ImageFont

    target.mkdir(parents=True, exist_ok=True)
    pages: list[pathlib.Path] = []

    def font(path: str, size: int):
        return ImageFont.truetype(path, size)

    # --- the report ---
    image = Image.new("RGB", (1240, 1650), (250, 250, 248))
    draw = ImageDraw.Draw(image)
    title, heading = font(BOLD, 46), font(BOLD, 32)
    body, small = font(REGULAR, 24), font(REGULAR, 20)
    margin = 70
    y = 70
    draw.text((margin, y), "Quartalsbericht der Innenarchitektur", font=title, fill=(28, 28, 32))
    y += 76
    draw.text((margin, y), "Ergebnisse des zweiten Quartals", font=heading, fill=(28, 28, 32))
    y += 62
    for line in (
        "Der Bericht fasst den Stand des Projekts zusammen und nennt die",
        "Zahlen des Quartals. Der Anhang erklaert die Aufteilung der Kosten",
        "und beschreibt die naechsten Schritte fuer die Planung.",
    ):
        draw.text((margin, y), line, font=body, fill=(28, 28, 32))
        y += 38
    y += 26
    columns = [margin, margin + 380, margin + 700]
    rows = (
        ("Posten", "Betrag", "Anteil"),
        ("Miete", "1200", "48 %"),
        ("Strom", "80", "3 %"),
        ("Planung", "1200", "49 %"),
    )
    for index, row in enumerate(rows):
        row_y = y + index * 46
        for x, value in zip(columns, row):
            draw.text((x, row_y), value, font=font(BOLD if index == 0 else REGULAR, 22), fill=(28, 28, 32))
        if index == 0:
            draw.line([(margin - 10, row_y + 34), (1240 - margin + 10, row_y + 34)], fill=(90, 90, 96), width=2)
    y += len(rows) * 46 + 40
    draw.rectangle([margin, y, margin + 520, y + 240], fill=(214, 222, 232), outline=(120, 132, 148), width=2)
    draw.polygon(
        [(margin + 40, y + 210), (margin + 170, y + 120), (margin + 290, y + 170),
         (margin + 380, y + 60), (margin + 480, y + 210)],
        fill=(96, 128, 170),
    )
    draw.text((margin, y + 262), "Abbildung 1: Verlauf der Kosten je Monat", font=small, fill=(28, 28, 32))
    y += 320
    draw.text((margin, y), "Ausblick", font=heading, fill=(28, 28, 32))
    y += 58
    for line in (
        "Im dritten Quartal werden die remaining Kosten auf die beiden",
        "grossen Posten verteilt. Die Planung bleibt unveraendert.",
    ):
        draw.text((margin, y), line, font=body, fill=(28, 28, 32))
        y += 38
    report = target / "page_report.png"
    image.save(report)
    pages.append(report)

    # --- the application window (dark, like the app itself) ---
    image = Image.new("RGB", (1280, 800), (32, 34, 40))
    draw = ImageDraw.Draw(image)
    body = font(REGULAR, 22)
    heading = font(BOLD, 28)
    draw.rectangle([0, 0, 1280, 60], fill=(48, 52, 62))
    draw.text((30, 16), "Projektuebersicht", font=heading, fill=(235, 236, 240))
    columns = [40, 420, 780, 1080]
    rows = (
        ("Aufgabe", "Verantwortlich", "Status", "Datum"),
        ("Grundriss zeichnen", "Weber", "In Arbeit", "12.03."),
        ("Kosten kalkulieren", "Bender", "Offen", "18.03."),
        ("Abnahme", "Weber", "Fertig", "22.03."),
    )
    for index, row in enumerate(rows):
        row_y = 110 + index * 56
        for x, value in zip(columns, row):
            draw.text((x, row_y), value, font=body, fill=(225, 228, 234))
        draw.line([(30, row_y + 40), (1250, row_y + 40)], fill=(70, 74, 84), width=1)
    draw.text((40, 400), "Notizen", font=heading, fill=(235, 236, 240))
    note_y = 450
    for line in (
        "Der Grundriss folgt dem Bauvortrag, die Kalkulation liegt seit",
        "dem zweiten Quartal unverändert vor. Die Abnahme ist für den",
        "22.03. geplant.",
    ):
        draw.text((40, note_y), line, font=body, fill=(200, 204, 212))
        note_y += 38
    screen = target / "page_screen.png"
    image.save(screen)
    pages.append(screen)
    return pages


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", default="/tmp/mindunload-ocr-benchmark", help="where the pages are written")
    args = parser.parse_args()

    pages = build_pages(pathlib.Path(args.images))
    for page in pages:
        png = page.read_bytes()
        start = time.perf_counter()
        text, degraded = screens.ocr(png)
        elapsed = time.perf_counter() - start
        print(f"\n=== {page.name} — {elapsed:.2f} s, degraded={degraded}")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
