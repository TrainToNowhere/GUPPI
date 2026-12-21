"""Tags and categories every captured entry carries.

Two promises the app makes to itself. **A category from a short, fixed list — or
none:** tasks, ideas, goals and notes are filed under one of a handful of general
areas the user can extend ("Arbeit", "Gesundheit", ...), and an entry that fits
none of them stays without one, shown as "Unsortiert", instead of getting an area
made up for it. **One tag per topic an entry is about — never zero:** the finer
distinction lives in the tags. **Appointments have a list of their own**
("Urlaub", "Freizeit", "Arbeit", "Arzt" — the user, 2026-12-02), kept the same
way under its own setting. Shopping items keep their free list name.

They matter because everything that makes the organizer useful hangs off them:
the lists are grouped by category, the question mode filters by tag and
category, and a meeting page is only findable by what it covers.

The model picks from the list (its output is restricted to it, see
llm/schemas.py) and names the tags; a tag it reuses is worth more than a tag it
invents next to it. What it forgets is filled in here, deterministically,
because "the model usually does it" is not a promise.
"""

from __future__ import annotations

import re

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Setting
from guppi.i18n import t
from guppi.services import settings

# The types filed under the general category list. Appointments are filed under
# a list of their own; shopping items keep their list name, which is free text.
CATEGORISED_TYPES = frozenset({"TASK", "IDEA", "GOAL", "NOTE"})

# The two lists: the setting each one is stored in, its default in the interface
# language, and the entry types filed under it.
ENTRY = "entry"
APPOINTMENT = "appointment"
_LISTS = {
    ENTRY: ("categories", "taxonomy.categories.default", CATEGORISED_TYPES),
    APPOINTMENT: ("appointment_categories", "taxonomy.appointment_categories.default", frozenset({"APPOINTMENT"})),
}
# Item.category is a String(200).
MAX_CATEGORY_LENGTH = 200
# Every category lengthens the prompt and the output grammar of each capture.
MAX_CATEGORIES = 50
# Stored when the last category was deleted: an empty setting means "never
# customised" and yields the default list, so "no categories" needs a value of
# its own. No real name can collide with it — its slug is empty.
NO_CATEGORIES = "-"
# Where work that the app recognises without a model goes: imported Jira and
# Confluence tasks, and a meeting recorded in a calendar appointment (#1461).
WORK_CATEGORY = "Arbeit"

# An entry with twenty tags is a tag soup, not an entry.
MAX_TAGS = 6

# Words that name no topic. English and German, because the tags live in the
# user's language while this list is written once.
STOPWORDS = frozenset(
    """
    der die das den dem des ein eine einen einem einer eines und oder aber
    nicht kein keine mit ohne für fuer von vom zum zur auf aus bei nach vor
    über ueber unter zwischen durch gegen wegen ist sind war waren wird werden
    hat haben hatte kann können koennen muss muessen soll sollen will wollen
    noch schon auch nur mal bitte sowie thema themen sache sachen heute morgen
    gestern termin termine aufgabe aufgaben notiz notizen meeting treffen
    the a an and or but not no with without for from to at on in of by about
    is are was were be been has have had can could must should will would
    today tomorrow yesterday note task tasks topic issue
    herr herrn frau dr prof mr mrs ms
    """.split()
)
# The last line: salutations and titles name a person's form of address, never a
# topic — "Abstimmung mit Frau Hofmann" was tagged "frau" (lived in, E64).

_CLEAN = re.compile(r"[^\w\s+-]")


def slug(value: str) -> str:
    """A tag or category as this app writes it: lowercase, one word."""
    text = _CLEAN.sub(" ", (value or "").strip().lstrip("#"))
    return re.sub(r"[\s-]+", "-", " ".join(text.split()).casefold()).strip("-")


def _list(kind: str) -> tuple[str, str, frozenset[str]]:
    if kind not in _LISTS:
        raise ValueError(f"no category list of kind {kind!r}")
    return _LISTS[kind]


def kind_of(item_type: str) -> str | None:
    """The list an entry type is filed under, or None for a free category."""
    return next((kind for kind, (_, _, types) in _LISTS.items() if item_type in types), None)


def categories(kind: str = ENTRY) -> list[str]:
    """The categories an entry may be filed under, in the user's order.

    Stored one per line in the list's setting once the user added one; until
    then the default list of the interface language.
    """
    key, default, _ = _list(kind)
    stored = settings.get(key) or t(default)
    if stored.strip() == NO_CATEGORIES:
        return []
    return [line.strip() for line in stored.splitlines() if line.strip()]


def capture_categories() -> list[str]:
    """Every name the capture may file under: both lists, each name once.

    One restriction for the model's answer; which list an entry's name must
    come from is settled per type afterwards (`resolve_category`).
    """
    names: list[str] = []
    for kind in _LISTS:
        names += [name for name in categories(kind) if name not in names]
    return names


def resolve_category(value: str | None, kind: str = ENTRY) -> str | None:
    """The list's spelling of a category, or None when it is not on the list.

    Compared by slug, so "arbeit" is "Arbeit"; anything else is no category at
    all rather than a new one — a new one is the user's decision.
    """
    wanted = slug(value or "")
    if not wanted:
        return None
    for name in categories(kind):
        if slug(name) == wanted:
            return name
    return None


def has_control_characters(value: str | None) -> bool:
    """A NUL, a bell, an escape — nothing a category name is typed with."""
    return any(ord(char) < 32 or ord(char) == 127 for char in value or "")


def add_category(name: str, kind: str = ENTRY) -> str:
    """Put a category on the list and return how it is spelled there.

    A name that is already on the list in another spelling is that entry — a
    second spelling would split a group in two. The whole list is stored, the
    defaults included, so adding one never drops the others.
    """
    if has_control_characters(name):
        raise ValueError("a category name has no control characters")
    cleaned = " ".join((name or "").split())
    if not slug(cleaned):
        raise ValueError("a category needs a name")
    if len(cleaned) > MAX_CATEGORY_LENGTH:
        raise ValueError(f"a category is at most {MAX_CATEGORY_LENGTH} characters")
    key, _, _ = _list(kind)
    existing = resolve_category(cleaned, kind)
    if existing is not None:
        return existing
    if len(categories(kind)) >= MAX_CATEGORIES:
        raise ValueError(f"the list holds at most {MAX_CATEGORIES} categories")
    settings.set(key, "\n".join([*categories(kind), cleaned]))
    return cleaned


# A colour per appointment category (#1520, the user 2026-12-03): one of a fixed
# palette, stored per category under COLOR_KEY_PREFIX + its slug, so a colour
# follows the category whatever its spelling. The web UI draws it as a stripe at
# the left of the calendar row (tokens.css --appt-<key>). Since #1727 (the user,
# 2026-12-09) the app assigns it, there is no choice in the settings: a category
# without one gets the first colour no other category holds, and keeps it — a
# colour moves only when its category is deleted.
COLOR_KEY_PREFIX = "appointment_color:"
APPOINTMENT_PALETTE = ("red", "orange", "ochre", "green", "teal", "blue", "violet", "pink")


def appointment_colors() -> dict[str, str]:
    """Every appointment category with its colour, in the list's order; assigns the missing ones."""
    names = categories(APPOINTMENT)
    held: dict[str, str] = {}
    for name in names:
        value = settings.get(COLOR_KEY_PREFIX + slug(name)) or ""
        if value in APPOINTMENT_PALETTE and value not in held.values():  # a twin (an old choice) gets its own
            held[name] = value
    for name in names:
        if name in held:
            continue
        free = [color for color in APPOINTMENT_PALETTE if color not in held.values()]
        # More categories than colours: the palette goes round again.
        held[name] = free[0] if free else APPOINTMENT_PALETTE[len(held) % len(APPOINTMENT_PALETTE)]
        settings.set(COLOR_KEY_PREFIX + slug(name), held[name])
    return {name: held[name] for name in names}


def delete_category(name: str, kind: str = ENTRY) -> list[str]:
    """Take a category off the list and return the list that remains.

    Entries filed under it lose their category and show up as "Unsortiert" —
    deleting a name must not leave entries pointing at a group that no longer
    exists. Only the types filed under the list are touched; a shopping item's
    list name or an appointment's category with the same text is free text. The
    remaining list is stored whole (the defaults included, as in `add_category`),
    in the same transaction as the cleared entries. Raises KeyError when the
    name is not on the list.
    """
    key, _, types = _list(kind)
    existing = resolve_category(name, kind)
    if existing is None:
        raise KeyError(name)
    remaining = [entry for entry in categories(kind) if slug(entry) != slug(existing)]
    with session() as s:
        row = s.get(Setting, key)
        value = "\n".join(remaining) or NO_CATEGORIES
        if row is None:
            s.add(Setting(key=key, value=value))
        else:
            row.value = value
        # Compared by slug like resolve_category, so "arbeit" and "Arbeit" are one.
        for item in s.query(Item).filter(
            Item.type.in_([ItemType[type_] for type_ in types]),
            Item.category.is_not(None),
        ):
            if slug(item.category) == slug(existing):
                item.category = None
    if kind == APPOINTMENT:
        settings.set(COLOR_KEY_PREFIX + slug(existing), "")  # its colour is free again (#1727)
    return remaining


def ensure_tags(
    title: str,
    given: list[str] | tuple[str, ...] = (),
    extra: list[str] | tuple[str, ...] = (),
    known: set[str] | tuple[str, ...] = (),
) -> list[str]:
    """The tags an entry gets: at least one, never a near-duplicate.

    `extra` is for tags the app knows better than the model does — a meeting
    page's section headings are its topics, by construction. When everything is
    empty the title carries the topic, and the words of the title are all that
    is left to name it.
    """
    spelling = {slug(tag): tag for tag in known}
    # Spellings the user merged (services/tag_variants.py) fold onto the one
    # they kept.
    from guppi.services.tag_variants import aliases

    alias = aliases()
    tags: list[str] = []
    for candidate in [*given, *extra]:
        tag = slug(candidate)
        tag = alias.get(tag, tag)
        if tag and tag not in tags:
            tags.append(spelling.get(tag, tag))
    if not tags:
        tags = _from_title(title)
    return tags[:MAX_TAGS]


def _from_title(title: str) -> list[str]:
    """Last resort: the meaningful words of the title.

    Not clever — there is no tagger here — but an entry with the words of its
    own headline as tags can be found, and one with no tags cannot.
    """
    words = [slug(word) for word in (title or "").split()]
    meaningful = [word for word in words if word and word not in STOPWORDS and len(word) > 2]
    return meaningful[:3] or ([slug(title)] if slug(title) else [t("taxonomy.tag.default")])


def topics_from_markdown(text: str) -> list[str]:
    """The topics of a written page: its `## ` headings, as tags.

    A meeting page is sectioned by topic — that is what the meeting prompt asks
    for — so its headings *are* the list of topics it covers. Derived here
    rather than asked of a model, because this way it cannot be forgotten.
    """
    topics = []
    for line in (text or "").splitlines():
        if not line.startswith("## "):
            continue
        topic = slug(line[3:])
        if topic and topic not in topics:
            topics.append(topic)
    return topics


def placeholder_tags() -> frozenset[str]:
    """The placeholder tag in every language, as slugs: it says "no topic"."""
    from guppi.i18n import TRANSLATIONS

    return frozenset(
        slug(strings["taxonomy.tag.default"])
        for strings in TRANSLATIONS.values()
        if "taxonomy.tag.default" in strings
    )
