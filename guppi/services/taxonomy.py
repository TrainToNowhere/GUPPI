"""Tags and categories every captured entry carries.

Two promises the app makes to itself. **A category from a short, fixed list — or
none:** tasks, ideas, goals and notes are filed under one of a handful of general
areas the user can extend ("Arbeit", "Gesundheit", ...), and an entry that fits
none of them stays without one, shown as "Unsortiert", instead of getting an area
made up for it. **One tag per topic an entry is about — never zero:** the finer
distinction lives in the tags. Shopping items and appointments keep their own
free category (the list name, "Kalender"); `ensure_category` is for them.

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

from guppi.i18n import t
from guppi.services import settings

# The types filed under the fixed category list. Shopping items keep their list
# name and appointments their calendar category — both are free text.
CATEGORISED_TYPES = frozenset({"TASK", "IDEA", "GOAL", "NOTE"})
# Item.category is a String(200).
MAX_CATEGORY_LENGTH = 200
# Every category lengthens the prompt and the output grammar of each capture.
MAX_CATEGORIES = 50

# An entry with twenty tags is a tag soup, not an entry.
MAX_TAGS = 6
# A tag is a label, not a sentence.
MAX_TAG_LENGTH = 40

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
    """.split()
)

_CLEAN = re.compile(r"[^\w\s+-]")


def slug(value: str) -> str:
    """A tag or category as this app writes it: lowercase, one word."""
    text = _CLEAN.sub(" ", (value or "").strip().lstrip("#"))
    return re.sub(r"\s+", "-", " ".join(text.split()).casefold()).strip("-")


def categories() -> list[str]:
    """The categories an entry may be filed under, in the user's order.

    Stored one per line in the `categories` setting once the user added one;
    until then the default list of the interface language.
    """
    stored = settings.get("categories") or t("taxonomy.categories.default")
    return [line.strip() for line in stored.splitlines() if line.strip()]


def resolve_category(value: str | None) -> str | None:
    """The list's spelling of a category, or None when it is not on the list.

    Compared by slug, so "arbeit" is "Arbeit"; anything else is no category at
    all rather than a new one — a new one is the user's decision.
    """
    wanted = slug(value or "")
    if not wanted:
        return None
    for name in categories():
        if slug(name) == wanted:
            return name
    return None


def has_control_characters(value: str | None) -> bool:
    """A NUL, a bell, an escape — nothing a category name is typed with."""
    return any(ord(char) < 32 or ord(char) == 127 for char in value or "")


def add_category(name: str) -> str:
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
    existing = resolve_category(cleaned)
    if existing is not None:
        return existing
    if len(categories()) >= MAX_CATEGORIES:
        raise ValueError(f"the list holds at most {MAX_CATEGORIES} categories")
    settings.set("categories", "\n".join([*categories(), cleaned]))
    return cleaned


def ensure_category(
    value: str | None,
    known: set[str] | tuple[str, ...] = (),
    fallback_tags: list[str] | tuple[str, ...] = (),
) -> str:
    """The category an entry gets: what was given, a known spelling, or its topic.

    A near-duplicate category is worse than none — it splits a list in two — so
    a matching known name wins over the model's own spelling. When the model
    named none, the entry's own topic is a better guess than a placeholder: a
    task about "Stadtwerke" belongs under Stadtwerke even if nobody said so.
    """
    given = (value or "").strip()
    wanted = slug(given)
    if wanted:
        for existing in known:
            if slug(existing) == wanted:
                return existing
        return given
    for tag in fallback_tags:
        named = (tag or "").strip()
        if named and slug(named) not in STOPWORDS:
            return named[:1].upper() + named[1:]
    return default_category()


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
    tags: list[str] = []
    for candidate in [*given, *extra]:
        tag = slug(candidate)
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


def parse_tag_list(text: str | None) -> list[str]:
    """Tags as they are typed: "kunde, #Budget ; angebot" → ["kunde", "Budget", "angebot"].

    Commas and semicolons both work because both get typed, a leading "#" is
    what people write when they mean a tag, and the spelling of the first
    occurrence wins — the same tag written twice is one tag.
    """
    seen: dict[str, str] = {}
    for part in (text or "").replace(";", ",").split(","):
        name = part.strip().lstrip("#").strip()
        if not name:
            continue
        seen.setdefault(slug(name), name[:MAX_TAG_LENGTH])
    return list(seen.values())[:MAX_TAGS]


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


def default_category() -> str:
    """Where an entry goes when nobody said: visible, and easy to rename later."""
    return t("taxonomy.category.default")


def default_tag() -> str:
    return t("taxonomy.tag.default")
