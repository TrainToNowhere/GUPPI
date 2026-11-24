"""The structure of a recognised page.

The recognition returns boxes and text. What a reader sees — a heading, a
paragraph, a table, a figure — is taken from the geometry of those boxes:
services/ocr_layout.py.

The tests below use a synthetic page with a known geometry, so the structure
can be checked without an image and without a model.
"""

from __future__ import annotations

from guppi.services import ocr_layout


def _line(text, left, top, right, bottom, score=0.9):
    """One detected line: the four corners of its box."""
    points = [(left, top), (right, top), (right, bottom), (left, bottom)]
    return points, text, score


def test_a_big_line_is_a_heading():
    page = [
        _line("Quartalsbericht", 40, 40, 420, 80),   # clearly taller
        _line("Der Bericht fasst den Stand zusammen.", 40, 110, 460, 130),
        _line("Er nennt die Zahlen des Quartals.", 40, 145, 460, 165),
    ]

    text = ocr_layout.from_result(page)

    assert text.startswith("# Quartalsbericht")
    assert "Der Bericht fasst den Stand zusammen." in text


def test_a_heading_is_recognized_by_its_letters_not_by_its_box():
    """The height of a box lies: a line with descenders is taller than one
    without. The width of a letter does not lie — it grows with the font."""
    page = [
        # The same height as the body, but written in a larger font: the
        # letters are wider.
        _line("Ausblick", 40, 40, 101, 62),
        _line("Der Bericht fasst den Stand des Projekts zusammen und nennt die Zahlen.", 40, 110, 460, 132),
        _line("Der Anhang erklaert die Aufteilung der Kosten und die Schritte.", 40, 150, 460, 172),
    ]

    text = ocr_layout.from_result(page)

    assert "## Ausblick" in text


def test_a_heading_starts_a_new_paragraph():
    page = [
        _line("Ergebnisse", 40, 40, 220, 62),
        _line("Der Bericht fasst den Stand zusammen.", 40, 80, 535, 102),
        _line("Ausblick", 40, 130, 200, 152),
        _line("Im dritten Quartal bleibt die Planung.", 40, 170, 535, 192),
    ]

    text = ocr_layout.from_result(page)

    assert "## Ergebnisse\n\nDer Bericht" in text
    assert "## Ausblick\n\nIm dritten Quartal" in text


def test_lines_that_follow_each_other_are_one_paragraph():
    page = [
        _line("Der Bericht fasst den Stand zusammen.", 40, 110, 460, 130),
        _line("Er nennt die Zahlen des Quartals.", 40, 145, 460, 165),
        _line("Der Anhang erklaert die Zahlen.", 40, 180, 460, 200),
    ]

    text = ocr_layout.from_result(page)

    assert text.count("\n\n") == 0
    assert "Der Bericht fasst den Stand zusammen. Er nennt die Zahlen des Quartals." in text


def test_two_lines_side_by_side_are_a_table():
    page = [
        _line("Posten", 40, 60, 140, 80),
        _line("Betrag", 200, 60, 300, 80),
        _line("Miete", 40, 90, 140, 110),
        _line("1200", 200, 90, 300, 110),
        _line("Strom", 40, 120, 140, 140),
        _line("80", 200, 120, 300, 140),
    ]

    text = ocr_layout.from_result(page)

    assert "| Posten | Betrag |" in text
    assert "| Miete | 1200 |" in text
    assert "| Strom | 80 |" in text


def test_a_large_gap_is_a_picture():
    page = [
        _line("Umsatz im Quartal", 40, 40, 420, 60),
        _line("Die Grafik zeigt den Verlauf.", 40, 320, 460, 340),
    ]

    text = ocr_layout.from_result(page)

    assert ocr_layout.FIGURE_MARK in text


def test_a_table_followed_by_whitespace_is_no_picture():
    """A table often has room around it — that room is not a figure."""
    page = [
        _line("Posten", 40, 60, 140, 80),
        _line("Betrag", 200, 60, 300, 80),
        _line("Miete", 40, 90, 140, 110),
        _line("1200", 200, 90, 300, 110),
        _line("Ausblick", 40, 200, 200, 222),
        _line("Die Planung bleibt unveraendert.", 40, 240, 460, 262),
    ]

    text = ocr_layout.from_result(page)

    assert ocr_layout.FIGURE_MARK not in text


def test_the_structure_is_markdown():
    page = [
        _line("Protokoll", 40, 40, 300, 70),
        _line("Erster Punkt", 40, 110, 300, 130),
        _line("Zweiter Punkt", 40, 145, 300, 165),
    ]

    text = ocr_layout.from_result(page)

    assert "# Protokoll" in text
    assert "Erster Punkt" in text


def test_an_empty_page_gives_no_text():
    assert ocr_layout.from_result([]) == ""
    assert ocr_layout.from_result(None) == ""


def test_the_screen_service_uses_the_structure():
    """The screen reader hands back the structure, not a flat list of lines."""
    from guppi.services import screens

    page = [
        _line("Protokoll", 40, 40, 300, 70),
        _line("Erster Punkt", 40, 110, 300, 130),
        _line("Zweiter Punkt", 40, 145, 300, 165),
    ]

    text = screens.structured_text(page)

    assert "# Protokoll" in text
    assert "Erster Punkt" in text


def test_a_recognizer_without_boxes_still_returns_text():
    """Not every recognizer reports boxes — the text must not be lost."""
    from guppi.services import screens

    text = screens.structured_text([(None, "Erster Punkt", 0.9), (None, "Zweiter Punkt", 0.9)])

    assert "Erster Punkt" in text
    assert "Zweiter Punkt" in text


# --- windows, lists and code (#1361, journal E52) --------------------------


def test_a_sidebar_next_to_an_article_is_no_table():
    """Two windows side by side are read one after the other, not row by row:
    lines that only happen to stand at the same height are no table."""
    page = [
        # A sidebar's entries stand further apart than the lines of text next to it.
        _line("Übersicht", 40, 200, 110, 220),
        _line("Im Oktober haben wir die Produktion der Visitenkarten auf das neue", 300, 204, 780, 224),
        _line("Papier umgestellt. Die Rückmeldungen der Kunden waren durchweg gut,", 300, 226, 790, 246),
        _line("Projekte", 40, 236, 100, 256),
        _line("nur bei sehr dunklen Motiven gab es Beschwerden.", 300, 248, 640, 268),
        _line("Kalender", 40, 272, 106, 292),
    ]

    text = ocr_layout.from_result(page)

    assert "|" not in text
    assert text.index("Kalender") < text.index("Im Oktober")
    assert "auf das neue Papier umgestellt." in text


def test_a_bar_across_the_top_is_read_before_the_columns_below_it():
    page = [
        _line("Startseite / Projekte / Relaunch", 40, 40, 640, 60),
        _line("Übersicht", 40, 200, 110, 220),
        _line("Projekte", 40, 222, 100, 242),
        _line("Der Relaunch startet im Januar mit der neuen Startseite.", 300, 200, 760, 220),
    ]

    text = ocr_layout.from_result(page)

    order = [text.index(part) for part in ("Startseite /", "Übersicht", "\nProjekte", "Der Relaunch")]
    assert order == sorted(order)


def test_list_items_keep_a_line_of_their_own():
    page = [
        _line("• Briefing an die Agentur schicken", 40, 100, 300, 120),
        _line("• Termin mit der Druckerei bestätigen", 40, 122, 320, 142),
        _line("– Papierstärke klären", 60, 144, 220, 164),
        _line("• Budget: 12.500 € netto", 40, 166, 230, 186),
    ]

    lines = ocr_layout.from_result(page).splitlines()

    assert [line.strip() for line in lines if line.strip()] == [
        "• Briefing an die Agentur schicken",
        "• Termin mit der Druckerei bestätigen",
        "– Papierstärke klären",
        "• Budget: 12.500 € netto",
    ]


def test_a_short_line_ends_where_it_was_broken():
    """The next line's first word would have fit on this one: the break was
    meant (a list without marks, an address, code) — it is kept."""
    page = [
        _line("Druckerei Becker", 40, 100, 160, 120),
        _line("Hauptstraße 12", 40, 122, 150, 142),
        _line("97080 Würzburg", 40, 144, 150, 164),
    ]

    lines = [line for line in ocr_layout.from_result(page).splitlines() if line.strip()]

    assert lines == ["Druckerei Becker", "Hauptstraße 12", "97080 Würzburg"]


def test_lines_in_a_wider_font_one_after_another_are_no_headings():
    """Code in a monospace font has wider letters than the body text. One such
    line could be a heading; three in a row are a block in another font."""
    body = [
        _line("Der Bericht fasst den Stand des Projekts zusammen und nennt die Zahlen.", 40, 40, 460, 60),
        _line("Der Anhang erklaert die Aufteilung der Kosten und die Schritte danach.", 40, 62, 460, 82),
    ]
    code = [
        _line("def total(items):", 40, 120, 162, 140),
        _line("return sum(i.price for i in items)", 70, 142, 315, 162),
        _line("# TODO: Rabatt ab 10 Stück", 40, 164, 227, 184),
    ]

    text = ocr_layout.from_result(body + code)

    assert "## def total" not in text
    assert "def total(items):" in text
    assert "return sum(i.price for i in items)" in text


def test_a_wide_table_stays_a_table():
    """Columns far apart are still one table when their rows stand at the same
    heights — that is what a table is, and what two windows are not."""
    page = []
    for row, (key, title, who) in enumerate([
        ("Schlüssel", "Zusammenfassung", "Bearbeiter"),
        ("WEB-101", "Checkout prüfen", "Jonas"),
        ("WEB-102", "Preisliste", "Lisa"),
        ("WEB-103", "Versandkosten", "Mehmet"),
    ]):
        top = 100 + row * 30
        page += [
            _line(key, 40, top, 120, top + 20),
            _line(title, 400, top, 560, top + 20),
            _line(who, 900, top, 990, top + 20),
        ]

    text = ocr_layout.from_result(page)

    assert "| WEB-101 | Checkout prüfen | Jonas |" in text


def test_a_recognised_line_starting_with_a_hash_is_no_heading():
    """"# TODO" read off a screen is text: the next line still joins its block."""
    page = [
        _line("# TODO: Rabatt ab 10 Stück", 40, 100, 227, 120),
        _line("return total", 40, 122, 130, 142),
    ]

    text = ocr_layout.from_result(page)

    assert text == "# TODO: Rabatt ab 10 Stück\nreturn total"
