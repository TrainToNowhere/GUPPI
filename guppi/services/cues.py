"""Reminders that wait for a cue, not for a time — GUPPI as outsourced memory.

"Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen." A person's memory
brings that back when Kaya turns up, not at nine o'clock; a to-do list with
dates cannot. Here the cue is read from the sentence — deterministically,
without a model — and kept as a visible tag on the entry ("wenn-kaya"), so it
can be seen, searched ("#wenn-kaya") and removed like any tag, and needs no
new column. Later, an open cued entry comes back:

* in the chat, when a new sentence (or what it created) names the cue;
* on the overview, when one of today's appointments names it.

A cue word matches as a whole word ("Oma" is not in "Tomaten"). Done and
archived entries stay quiet.
"""

from __future__ import annotations

import re
from datetime import datetime, time

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import agenda
from guppi.services.stats_period import CLOSABLE

TAG_PREFIX = "wenn-"

_CUE = re.compile(
    r"^\s*(?:wenn|sobald|falls)\s+ich\s+(?P<condition>.+?)\s+"
    r"(?:sehe|treffe|spreche|anrufe|besuche|bin|gehe|fahre|telefoniere|schreibe|erreiche"
    # Work on a thing is a cue as well: "wenn ich parse_items.txt anfasse" (E46).
    r"|anfasse|öffne|bearbeite|ändere|arbeite)(?![\wäöüß])",
    re.IGNORECASE,
)
# Words of a condition that never are the cue itself.
_NOISE = frozenset(
    """das der die dem den des ein eine einem einen einer im in am an auf bei beim mit zum zur nach
    nächste nächsten mal wieder herrn herr frau hr fr doktor dr noch mal kurz
    fertig zurück fit wach müde krank gesund soweit bereit frei dran""".split()
)


def parse_cue(text: str) -> list[str]:
    """The cue words of a "wenn ich X sehe, …" sentence, or [] for any other."""
    match = _CUE.search(text or "")
    if not match:
        return []
    words = re.findall(r"[\wäöüß]{3,}", match.group("condition").casefold())
    return [word for word in words if word not in _NOISE]


MAX_ACTION_WORDS = 8


def action_of(text: str) -> str | None:
    """What to do once the cue appears: the part after the condition
    ("…, nach dem Beamer fragen"), if short enough to be a title."""
    match = _CUE.search(text or "")
    if not match:
        return None
    rest = text[match.end():].lstrip(" ,:;-–")
    words = rest.split()
    if not 2 <= len(words) <= MAX_ACTION_WORDS:
        return None
    rest = rest.rstrip(" .!")
    return rest[0].upper() + rest[1:]


def tag_for(tokens: list[str]) -> str:
    return TAG_PREFIX + "-".join(tokens)


def _tokens_of(tag: str) -> list[str]:
    return [token for token in tag[len(TAG_PREFIX):].split("-") if token]


def _names(text: str, tokens: list[str]) -> bool:
    lowered = (text or "").casefold()
    return all(re.search(rf"(?<![\wäöüß]){re.escape(token)}(?![\wäöüß])", lowered) for token in tokens)


def open_cues() -> list[tuple[Item, list[str]]]:
    """Open entries waiting for a cue, with their cue words."""
    with session() as s:
        rows = list(
            s.scalars(
                select(Item).where(Item.archived_at.is_(None), Item.done.is_(False), Item.type.in_(CLOSABLE))
            ).all()
        )
    found = []
    for item in rows:
        for tag in item.tags or []:
            if tag.startswith(TAG_PREFIX) and _tokens_of(tag):
                found.append((item, _tokens_of(tag)))
                break
    return found


def triggered_by(text: str, exclude: set[int] | None = None) -> list[dict]:
    """The open cued entries a text names — for the chat after a capture."""
    return [
        {"id": item.id, "title": item.title, "cue": " ".join(tokens)}
        for item, tokens in open_cues()
        if item.id not in (exclude or set()) and _names(text, tokens)
    ]


def due_today(now: datetime | None = None) -> list[dict]:
    """Open cued entries whose cue one of today's appointments names."""
    now = now or datetime.now()
    start = datetime.combine(now.date(), time(0, 0))
    end = datetime.combine(now.date(), time(23, 59, 59))
    appointments = [
        item for item in agenda.list_between(start, end) if item.type is ItemType.APPOINTMENT
    ]
    hits = []
    for item, tokens in open_cues():
        meeting = next(
            (a for a in appointments if _names(f"{a.title} {a.notes or ''}", tokens)), None
        )
        if meeting is not None:
            hits.append({"id": item.id, "title": item.title, "cue": " ".join(tokens), "appointment": meeting.title})
    return hits
