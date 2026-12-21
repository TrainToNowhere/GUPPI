"""A shopping list made from an entry: one shopping item per ingredient.

The user asked the chat three times for "eine Einkaufsliste für das Spaghetti
Bolognese Rezept" (2026-11-26) and got one shopping item, "Zutaten für
Spaghetti Bolognese" — the parse call never saw the recipe. The ingredients
stand in the recipe's notes, and in 24 of the user's 30 recipe notes they stand
in a shape the app can read itself: a list under a "Zutaten" heading, or one
"Zutaten: a, b, c" line (GUPPI entry 1435, journal E100). So this is a lookup,
like the open-task list: exact, instant, and without a model.

The trigger is narrow on purpose. The sentence asks for a shopping list or the
ingredients, is no question, and names an existing note that has ingredients —
attached to the message, or by its title. "Milch auf die Einkaufsliste" names
no recipe and stays an ordinary capture.
"""

from __future__ import annotations

import re

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.i18n import t
from guppi.services import items as items_service
from guppi.services import shopping

# The list itself has to be asked for: "Zutaten" alone also stands in every
# message that wrote a recipe down — four of the user's did (E100).
_WANTS = re.compile(r"\b(?:einkaufsliste\w*|einkaufszettel|shopping\s+list)\b", re.IGNORECASE)
# An order is short; a pasted or photographed recipe is not one (E100: 3873 characters).
MAX_WORDS = 25
# A question about the list is no order to fill it.
_QUESTION = re.compile(
    r"^(?:was|wie|welche[rns]?|ist|sind|steht|stehen|gibt|habe|hab|what|is|are|do|does)\b|\?\s*$",
    re.IGNORECASE,
)
# "Kannst du eine Einkaufsliste … anlegen?" is a request put politely (the user's
# own try, E100): a question with a verb of making is an order.
_MAKE = re.compile(
    r"\b(?:anleg|leg\w*\s.*\ban\b|erstell|mach|setz|generier|schreib|create|make|build|put)\w*", re.IGNORECASE
)
# "Einkaufsliste: Brot, Butter" lists the items itself.
_OWN_ITEMS = re.compile(r"\b(?:einkaufsliste|einkaufszettel|shopping\s+list)\s*:", re.IGNORECASE)

_HEADING = re.compile(r"^\s*#{1,6}\s*(.+?)\s*#*\s*$")
_INGREDIENTS = re.compile(r"^(?:zutaten|ingredients)\b", re.IGNORECASE)
_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+?)\s*$")
_INLINE = re.compile(r"^\s*\**(?:zutaten|ingredients)\**\s*:\s*(.+)$", re.IGNORECASE)


def parse_request(text: str) -> bool:
    """Whether the sentence asks for a shopping list or ingredients at all."""
    cleaned = " ".join((text or "").split())
    if not cleaned or len(cleaned.split()) > MAX_WORDS or not _WANTS.search(cleaned):
        return False
    if _OWN_ITEMS.search(cleaned):
        return False
    return not _QUESTION.search(cleaned) or bool(_MAKE.search(cleaned))


# The words that make a capture's shopping items ingredients. "Rezept" alone is also a doctor's prescription.
_OF_A_RECIPE = re.compile(r"\b(?:zutaten\w*|ingredients?)\b", re.IGNORECASE)
_RECIPE = re.compile(r"\b(?:\w*rezept\w*|recipes?)\b", re.IGNORECASE)


def from_recipe(text: str) -> bool:
    """Whether a capture turns a recipe into shopping items (the way through the model)."""
    return bool(_OF_A_RECIPE.search(text or "") or (_WANTS.search(text or "") and _RECIPE.search(text or "")))


def recipe_named(text: str, titles: list[str]) -> str | None:
    """The longest of `titles` that stands in the sentence, compared without case."""
    folded = (text or "").casefold()
    found = [title for title in titles if title.strip() and title.casefold() in folded]
    return max(found, key=len) if found else None


def _plain(line: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), line).strip()


def _split(line: str) -> list[str]:
    """A comma list, the commas inside brackets kept: "Feta (oder Schafskäse, mild)"."""
    parts, depth, current = [], 0, ""
    for char in line:
        depth += char == "("
        depth -= char == ")" and depth > 0
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return [part.strip().rstrip(".").strip() for part in parts if part.strip().rstrip(".").strip()]


def ingredients(notes: str | None) -> list[str]:
    """The ingredients written in a note: the list under its "Zutaten" heading,
    else its "Zutaten: …" line. Nothing is guessed — a note without either has none."""
    lines = (notes or "").splitlines()
    for index, line in enumerate(lines):
        heading = _HEADING.match(line)
        if heading and _INGREDIENTS.match(_plain(heading.group(1))):
            found = []
            for following in lines[index + 1:]:
                if _HEADING.match(following):
                    break
                item = _LIST_ITEM.match(following)
                if item:
                    found.append(_plain(item.group(1)))
            if found:
                return found
    for line in lines:
        inline = _INLINE.match(line)
        if inline:
            return _split(_plain(inline.group(1)))
    return []


def _candidates(context: list[Item]) -> list[Item]:
    attached = [item for item in context if item.type == ItemType.NOTE]
    if attached:
        return attached
    with session() as s:
        return list(s.scalars(
            select(Item).where(Item.type == ItemType.NOTE, Item.archived_at.is_(None))
        ).all())


def requested_recipe(text: str, titles: list[str]) -> str | None:
    """The title a request for a shopping list names — judged on the sentence
    without that title. A note called "Einkaufsliste Baumarkt" carries the
    request word itself: "Die Notiz Einkaufsliste Baumarkt … umbenennen" was
    read as an order for its ingredients and the rename was lost (E110)."""
    if not parse_request(text):
        return None
    title = recipe_named(text, titles)
    if title is None:
        return None
    rest = re.sub(re.escape(title), " ", text, count=1, flags=re.IGNORECASE)
    return title if parse_request(rest) else None


def find_recipe(text: str, context: list[Item]) -> Item | None:
    """The note the request means: the one attached, or the one its title names."""
    if not parse_request(text):
        return None
    notes = _candidates(context)
    if context and len(notes) == 1:
        return notes[0]
    by_title = {item.title: item for item in notes}
    title = requested_recipe(text, list(by_title))
    return by_title.get(title) if title else None


def summary(recipe: Item) -> dict:
    """Create the shopping items and say what was done — the chat answer.

    The list holds articles, not amounts (task 1849); an ingredient the recipe
    names twice ("1 EL Butter", "30 g Butter") is one article."""
    names = [shopping.article(line) for line in ingredients(recipe.notes)]
    articles: dict[str, str] = {}
    for name in names:
        articles.setdefault(name.casefold(), name)
    found = list(articles.values())
    created = []
    for line in found:
        item = items_service.create(ItemType.SHOPPING_ITEM, line[:500], category=recipe.title)
        created.append({"id": item.id, "type": item.type.value, "title": item.title, "due_at": None})
    key = "shopping.from.none" if not found else "shopping.from.one" if len(found) == 1 else "shopping.from.other"
    return {
        "answer": t(key, n=len(found), title=recipe.title),
        "created": created, "links_created": 0, "applied": [], "unresolved": [], "uncategorised": [],
    }
