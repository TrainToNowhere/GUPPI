"""What the shopping list knows about itself: what is bought often, and which
open items are the same thing under another name.

Both are suggestions; the app writes nothing on its own (task 1742). "Often
bought" counts how often an article was ticked off in the last two months; the
duplicate check folds names apart only by a leading amount — "250 g Butter"
and "Butter" are one thing, and the user decides whether to merge them.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import settings

# How far back a purchase counts, from when an article is "often" bought, and
# how many suggestions the list shows.
FREQUENT_DAYS = 60
FREQUENT_MIN = 2
FREQUENT_LIMIT = 12

# An amount: a number (a fraction, a range, "2 x 400"), with a known unit or bare
# ("2 Zwiebeln"). A bare number needs a space after it, so "7Up" keeps its name.
_UNIT = (
    r"(?:(?:gestrichene?r?|gehäufte?r?|gestr\.|geh\.|kleine?r?|große?r?)\s+)?"
    r"(?:g|kg|mg|ml|l|cl|dl|liter|milliliter|gramm|kilo(?:gramm)?|stücke?|stueck|stk|el|tl|esslöffel|teelöffel|msp|"
    r"messerspitzen?|prisen?|priesen?|bund|päckchen|paeckchen|packung(?:en)?|packerl|pck|pkg|dosen?|glas|gläser|glaeser|"
    r"flaschen?|beutel|becher|tassen?|tüten?|tueten?|schalen?|zehen?|scheiben?|kopf|köpfe|koepfe|knollen?|stangen?|"
    r"zweige?|blatt|blätter|würfel|handvoll|schuss|spritzer|tropfen|"
    r"bunch|cloves?|slices?|cans?|cups?|tbsp|tsp|oz|lb)"
)
_NUMBER = r"(?:\d+\s*[½¼¾⅓⅔⅛]|\d+\s+\d/\d|\d+(?:[.,/]\d+)?|[½¼¾⅓⅔⅛])"
_AMOUNT = rf"(?:(?:ca\.?|circa|etwa)\s+)?{_NUMBER}(?:\s*(?:-|–|bis|x|×)\s*{_NUMBER})?"
_LEADING = re.compile(
    rf"^\s*(?:{_AMOUNT}\s*{_UNIT}(?!\w)\.?|{_AMOUNT}\.?(?=\s))\s*",
    re.IGNORECASE,
)
# Only in a recipe line: an amount in brackets or at the end ("Butter (30 g)", "Mehl: 200 g"), and one in words.
_BRACKETED = re.compile(rf"\s*\(\s*{_AMOUNT}\s*{_UNIT}(?!\w)\.?\s*\)", re.IGNORECASE)
_TRAILING = re.compile(rf"\s*[:,–-]?\s+{_AMOUNT}\s*{_UNIT}(?!\w)\.?\s*$", re.IGNORECASE)
_IN_WORDS = re.compile(
    r"^(?:etwas|(?:eine?n?\s+)?(?:prise|messerspitze|handvoll|schuss|spritzer|el|tl))\s+(?=\S)", re.IGNORECASE
)
# Articles taken out of "often bought", as their cores.
HIDDEN_SETTING = "shopping_frequent_hidden"


def core(title: str) -> str:
    """The name of a thing, without a leading amount and folded — the key two
    spellings of it share. Plain on purpose; a false positive is only ever a
    suggestion the user turns down."""
    text = _LEADING.sub("", (title or "").strip())
    return " ".join(text.split()).strip(" .,-–").casefold()


def article(line: str) -> str:
    """The article a recipe line names, without its amount (task 1849):
    "1 EL Tomatenmark" → "Tomatenmark". A line that is nothing but an amount stays."""
    text = _BRACKETED.sub("", " ".join((line or "").split()))
    text = _IN_WORDS.sub("", _LEADING.sub("", text))
    text = _TRAILING.sub("", text).strip(" ,:–-")
    return text[0].upper() + text[1:] if text else (line or "").strip()


def hidden() -> set[str]:
    """The cores the user took out of "often bought"."""
    try:
        value = json.loads(settings.get(HIDDEN_SETTING) or "[]")
    except ValueError:
        return set()
    return {str(entry) for entry in value} if isinstance(value, list) else set()


def set_hidden(key: str, hide: bool = True) -> None:
    """Take an article out of "often bought", or put it back (the undo)."""
    known = hidden()
    (known.add if hide else known.discard)(key)
    settings.set(HIDDEN_SETTING, json.dumps(sorted(known), ensure_ascii=False))


def _open_cores() -> set[str]:
    with session() as s:
        rows = s.scalars(
            select(Item).where(
                Item.type == ItemType.SHOPPING_ITEM,
                Item.done.is_(False),
                Item.archived_at.is_(None),
            )
        ).all()
    return {core(item.title) for item in rows}


def frequent(
    days: int = FREQUENT_DAYS,
    min_count: int = FREQUENT_MIN,
    limit: int = FREQUENT_LIMIT,
    now: datetime | None = None,
) -> list[dict]:
    """The articles ticked off most often in the last `days`.

    What is already open on a list is left out: it needs no tap to come back. So is
    what the user took out (`set_hidden`).
    """
    now = now or datetime.now()
    since = now - timedelta(days=days)
    with session() as s:
        rows = s.scalars(
            select(Item).where(
                Item.type == ItemType.SHOPPING_ITEM,
                Item.done.is_(True),
                Item.done_at.is_not(None),
                Item.done_at >= since,
                Item.archived_at.is_(None),
            )
        ).all()

    groups: dict[str, dict] = {}
    for item in rows:
        key = core(item.title)
        if not key:
            continue
        entry = groups.get(key)
        if entry is None:
            groups[key] = {
                "core": key,
                "title": item.title,
                "list": item.category,
                "count": 1,
                "last": item.done_at,
            }
            continue
        entry["count"] += 1
        # The cleanest name is the one to show — and to write back.
        if len(item.title) < len(entry["title"]) or (
            len(item.title) == len(entry["title"]) and item.done_at > entry["last"]
        ):
            entry["title"] = item.title
            entry["list"] = item.category
            entry["last"] = item.done_at

    left_out = _open_cores() | hidden()
    found = [entry for entry in groups.values() if entry["count"] >= min_count and entry["core"] not in left_out]
    found.sort(key=lambda entry: (-entry["count"], entry["title"].casefold()))
    return found[:limit]


def duplicates() -> list[dict]:
    """Open items of one list that share a core — a merge the user may confirm."""
    with session() as s:
        rows = s.scalars(
            select(Item)
            .where(
                Item.type == ItemType.SHOPPING_ITEM,
                Item.done.is_(False),
                Item.archived_at.is_(None),
            )
            .order_by(Item.category, Item.id)
        ).all()

    groups: dict[tuple[str, str], list[Item]] = {}
    for item in rows:
        key = core(item.title)
        if not key:
            continue
        groups.setdefault((item.category or "", key), []).append(item)

    out = []
    for (category, key), items in groups.items():
        if len(items) < 2:
            continue
        # The cleanest (shortest) name first: that is the one a merge keeps.
        items.sort(key=lambda item: (len(item.title), item.id))
        out.append({
            "core": key,
            "list": category,
            "items": [{"id": item.id, "title": item.title} for item in items],
        })
    out.sort(key=lambda group: group["items"][0]["title"].casefold())
    return out
