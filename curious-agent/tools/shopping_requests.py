"""E100: is "a shopping list for the recipe X" recognised — and nothing else?

GUPPI entry 1435, the user: shopping lists are to be made from entries. In the chat (2026-11-26) three tries of
"lege eine einkaufsliste für das Spaghetti Bolognese Rezept an" made one shopping item "Zutaten für Spaghetti
Bolognese". The request rule (`shopping_from.parse_request`) is checked here against invented sentences, with
invented recipe titles; DEV shaped it, HELD_OUT is run once afterwards.

Usage: .venv/bin/python curious-agent/tools/shopping_requests.py [--held-out]
"""

import sys

from guppi.services import shopping_from

TITLES = ["Spaghetti Bolognese", "Quinoa-Salat", "Rotes Thai-Curry mit Gemüse und Reis", "Linsensuppe",
          "Pasta al Pollo", "Kürbissuppe"]

# (sentence, the recipe it asks for, or None = not a request)
DEV = [
    ("lege eine einkaufsliste für das Spaghetti Bolognese Rezept an", "Spaghetti Bolognese"),
    ("Einkaufsliste für Quinoa-Salat", "Quinoa-Salat"),
    ("setz die Zutaten vom Rotes Thai-Curry mit Gemüse und Reis auf die Einkaufsliste",
     "Rotes Thai-Curry mit Gemüse und Reis"),
    ("erstelle eine Einkaufsliste aus dem Rezept Linsensuppe", "Linsensuppe"),
    ("Milch auf die Einkaufsliste", None),
    ("Einkaufsliste: Brot, Butter, Eier", None),
    ("was steht auf der einkaufsliste?", None),
    ("Notiz: Einkaufsliste für die Party planen", None),
    ("Linsensuppe kochen am Sonntag", None),
]

HELD_OUT = [
    ("mach mir eine Einkaufsliste für Pasta al Pollo", "Pasta al Pollo"),
    ("Zutaten für die Kürbissuppe auf die Einkaufsliste setzen", "Kürbissuppe"),
    ("shopping list for Quinoa-Salat", "Quinoa-Salat"),
    ("Kürbis auf die Einkaufsliste", None),
    ("Einkaufsliste für den Grillabend am Samstag", None),
    ("Ist die Kürbissuppe noch auf der Einkaufsliste?", None),
]


def main() -> None:
    cases = HELD_OUT if "--held-out" in sys.argv else DEV
    right = 0
    for sentence, wanted in cases:
        got = shopping_from.recipe_named(sentence, TITLES) if shopping_from.parse_request(sentence) else None
        right += got == wanted
        if got != wanted:
            print(f"wrong: {sentence!r} -> {got!r}, wanted {wanted!r}")
    print(f"{right}/{len(cases)} right")


if __name__ == "__main__":
    main()
