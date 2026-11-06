"""The structure of a recognised page.

The recognition returns boxes and text. What a reader sees — a heading, a
paragraph, a table, a figure — is taken from the geometry of those boxes:
services/ocr_layout.py.

The tests below use a synthetic page with a known geometry, so the structure
can be checked without an image and without a model.
"""

from __future__ import annotations

from mindunload.services import ocr_layout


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
    from mindunload.services import screens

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
    from mindunload.services import screens

    text = screens.structured_text([(None, "Erster Punkt", 0.9), (None, "Zweiter Punkt", 0.9)])

    assert "Erster Punkt" in text
    assert "Zweiter Punkt" in text
