"""Data access for ASK/REVIEW: period queries, search, backlog.

Questions about a period get REAL data over that period (lesson learned #2).
All data handed to the model carries weekdays (lesson learned #3) — formatted
here, never computed by the model.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from sqlalchemy import String, cast, or_, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemEvent, ItemType, Priority
from guppi.llm.prompts import external_notes, external_title, format_date
from guppi.services import chunking
from guppi.services import recurrence

BACKLOG_MIN_AGE_DAYS = 3

# How much of an entry's own text travels with it, in characters. A question
# narrowed to a few entries may quote them; a broad one gets the gist of each —
# and the whole block stays inside what a model can hold, because a model's window
# is finite and what does not fit is lost.
NOTES_FEW = 2000
NOTES_EACH = 400
# A list ranked by relevance (Ask's hybrid search) gives each note a whole chunk of the vector index: with 400
# characters 44 % of the found passages were cut, and a whole chunk answered right more often, 13:2 discordant
# over four samples (journal E155). Not for lists in date order: there the asked-about note may come late and
# would lose its text to the ones before it (ask_excerpt.py: 173 -> 139 of 181 visible).
NOTES_RANKED = chunking.CHUNK
NOTES_BUDGET = 8000

# How long an appointment runs when nothing says otherwise — an entry with a
# start but no end still occupies an hour on the grid, and a recording that falls
# into it is still that appointment.
APPOINTMENT_MINUTES = 60


def list_between(start: datetime, end: datetime) -> list[Item]:
    """All non-archived entries due in [start, end] — the list_agenda logic."""
    with session() as s:
        rows = list(
            s.scalars(
                select(Item)
                .where(Item.archived_at.is_(None), Item.due_at >= start, Item.due_at <= end)
                .order_by(Item.due_at)
            ).all()
        )
    return [item for item in rows if not recurrence.is_exception(item)]


# Rank a wider field than the caller gets back: the SQL order is by due date,
# and a tag match that happens to be due later would otherwise be cut off
# before it could be ranked first.
SEARCH_CANDIDATES = 10


def search(keywords: list[str], limit: int = 30) -> list[Item]:
    from guppi.services.query import ESCAPE, contains_pattern

    keywords = [k for k in keywords if k.strip()]
    if not keywords:
        return []
    clauses = []
    for keyword in keywords:
        # "#kunde" is a tag and nothing else. Searching it as prose would find
        # every note that happens to mention the word, and as a JSON substring
        # it finds nothing at all — the tags are stored without the hash.
        pattern = contains_pattern(keyword.lstrip("#"))
        if keyword.startswith("#"):
            clauses.append(cast(Item.tags, String).ilike(pattern, escape=ESCAPE))
            continue
        clauses.append(
            or_(
                Item.title.ilike(pattern, escape=ESCAPE),
                Item.notes.ilike(pattern, escape=ESCAPE),
                Item.category.ilike(pattern, escape=ESCAPE),
                cast(Item.tags, String).ilike(pattern, escape=ESCAPE),
            )
        )
    with session() as s:
        rows = list(
            s.scalars(
                select(Item)
                .where(Item.archived_at.is_(None), or_(*clauses))
                .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
                .limit(limit * SEARCH_CANDIDATES)
            ).all()
        )
    # What the question most likely meant comes first: an entry that *carries*
    # the word as a tag or a category before one whose notes merely mention it.
    # The due-date order inside each class survives (the sort is stable), and
    # the caller's data block then spends its note budget on the right entries.
    # SQL found every entry that contains the word somewhere; a short word
    # ("KI") has to stand on its own, or it finds every "Kinder" as well.
    from guppi.services.query import word_pattern

    patterns = [word_pattern(keyword.lstrip("#")) for keyword in keywords if keyword.strip()]
    rows = [
        item for item in rows
        if any(
            pattern.search(text)
            for pattern in patterns
            for text in (item.title, item.notes or "", item.category or "", " ".join(item.tags or []))
        )
    ]
    terms = [keyword.lstrip("#").casefold() for keyword in keywords if keyword.strip()]
    rows.sort(key=lambda item: _relevance(item, terms), reverse=True)
    return rows[:limit]


def _relevance(item: Item, terms: list[str]) -> tuple[bool, bool, bool, bool]:
    """Tag, category, title, notes — most specific first."""
    tags = [tag.casefold() for tag in (item.tags or [])]
    category = (item.category or "").casefold()
    title = item.title.casefold()
    notes = (item.notes or "").casefold()
    return (
        any(term in tag for term in terms for tag in tags),
        any(term in category for term in terms),
        any(term in title for term in terms),
        any(term in notes for term in terms),
    )


def matches_filters(item: Item, categories: list[str], tags: list[str]) -> bool:
    """Does an entry answer to the category or the tag a question named?

    Structural, not a keyword: a question that names a category wants the
    entries *of* that category, not everything plus those. Naming both wants
    entries that have both. Case does not matter, and a tag is asked for with
    or without its "#".
    """
    wanted = [c.strip().casefold() for c in categories if c.strip()]
    if wanted and not any(word in (item.category or "").casefold() for word in wanted):
        return False
    wanted_tags = {_tag(word) for word in tags if _tag(word)}
    if wanted_tags:
        have = {_tag(tag) for tag in (item.tags or [])}
        if not wanted_tags & have:
            return False
    return True


def _tag(word: str) -> str:
    return word.strip().lstrip("#").casefold()


def known_tags() -> set[str]:
    """Every tag in use, case-folded.

    It lets the app tell a tag from a search word without guessing at the
    wording: a keyword that *is* a tag someone uses is a tag. German "Tag"
    means day as well, and a model reads it as one often enough.
    """
    with session() as s:
        rows = s.scalars(select(Item.tags).where(Item.archived_at.is_(None))).all()
    return {_tag(tag) for tags in rows for tag in (tags or []) if _tag(tag)}


def filter_items(categories: list[str], tags: list[str], limit: int = 100) -> list[Item]:
    """Entries of the given categories and tags, newest due date first.

    The tags live in a JSON column, so the sieve is Python's rather than SQL's;
    a single user's organizer is small enough for that to be the simpler and
    more honest answer.
    """
    with session() as s:
        items = list(
            s.scalars(
                select(Item)
                .where(Item.archived_at.is_(None))
                .order_by(Item.done, Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
            ).all()
        )
    return [item for item in items if matches_filters(item, categories, tags)][:limit]


def appointment_spans(start: datetime, end: datetime) -> list[tuple[Item, datetime, datetime | None, bool]]:
    """Every appointment in [start, end] as (item, start, end, is_occurrence),
    series expanded — the one answer to "which appointments lie here" for the
    calendar (`/api/appointments`) and the statistics' time in appointments."""
    spans: list[tuple[Item, datetime, datetime | None, bool]] = [
        (item, item.due_at, item.end_at, False)
        for item in list_between(start, end)
        if item.type is ItemType.APPOINTMENT and not item.recurrence
    ]
    for series in recurring_until(end, [ItemType.APPOINTMENT]):
        for occurrence in recurrence.occurrences_between(series, start, end):
            spans.append((occurrence.item, occurrence.due_at, occurrence.end_at, True))
    return spans


def recurring_until(end: datetime, types: list[ItemType] | None = None) -> list[Item]:
    """Unarchived recurring items whose series has started by `end`."""
    with session() as s:
        query = select(Item).where(
            Item.archived_at.is_(None),
            Item.recurrence.is_not(None),
            Item.due_at.is_not(None),
            Item.due_at <= end,
        )
        if types:
            query = query.where(Item.type.in_(types))
        return list(s.scalars(query).all())


def done_between(start: datetime, end: datetime) -> list[Item]:
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.done.is_(True), Item.done_at >= start, Item.done_at <= end)
                .order_by(Item.done_at)
            ).all()
        )


def created_between(start: datetime, end: datetime) -> list[Item]:
    with session() as s:
        return list(
            s.scalars(
                select(Item)
                .where(Item.created_at >= start, Item.created_at <= end, Item.archived_at.is_(None))
                .order_by(Item.created_at)
            ).all()
        )


def open_items(
    types: list[ItemType], now: datetime | None = None, limit: int | None = 30
) -> list[Item]:
    """Open (undone, unarchived, unsnoozed) entries of the given types.

    Ordered dated-first by due date, so overdue entries lead the list. A
    ``limit`` of None returns every entry.
    """
    now = now or datetime.now()
    with session() as s:
        query = (
            select(Item)
            .where(
                Item.archived_at.is_(None),
                Item.done.is_(False),
                Item.type.in_(types),
                or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
            )
            .order_by(Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
        )
        if limit is not None:
            query = query.limit(limit)
        return [item for item in s.scalars(query).all() if not recurrence.is_exception(item)]


def open_tasks(now: datetime | None = None, limit: int = 30) -> list[Item]:
    """Open tasks/goals: overdue first, then by due date."""
    return open_items([ItemType.TASK, ItemType.GOAL], now, limit)


def backlog(now: datetime | None = None, limit: int | None = 10) -> list[Item]:
    """Undated, undone tasks/ideas that have been sitting for a few days."""
    now = now or datetime.now()
    cutoff = now - timedelta(days=BACKLOG_MIN_AGE_DAYS)
    with session() as s:
        query = (
            select(Item)
            .where(
                Item.archived_at.is_(None),
                Item.done.is_(False),
                Item.due_at.is_(None),
                Item.type.in_([ItemType.TASK, ItemType.IDEA]),
                Item.created_at <= cutoff,
                or_(Item.snoozed_until.is_(None), Item.snoozed_until <= now),
            )
            .order_by(Item.created_at)
        )
        if limit is not None:
            query = query.limit(limit)
        return list(s.scalars(query).all())


def format_items(
    items: list[Item],
    include_status: bool = False,
    include_created: bool = False,
    include_notes: bool = False,
    keywords: list[str] | None = None,
    passages: dict[int, str] | None = None,
    ranked: bool = False,
) -> str:
    """English data labels (§5); weekdays always included.

    `include_created` adds the date an entry was *added*, which is the only way
    a model can answer a question about what is new: a due date says nothing
    about when something arrived.

    `include_notes` brings the entry's own text along. Without it a question can
    only ever be answered about titles — a wiki page *is* its notes, and "how
    high is the budget" lives in there, not in the heading. The excerpt is
    bounded on purpose: the whole text of thirty entries would fill the model's
    context, and what does not fit is lost.

    `keywords` are the words the question searched for. The search matches them
    anywhere in a note, so a note found by a word far back shows the passage
    around that word instead of its start — otherwise the model gets the right
    note and the wrong part of it (journal E122: 2 of 180 such passages were
    visible before).

    `passages` are the best passages the vector index found (E133): where an
    entry has one, it is the excerpt — the paragraph the question is about,
    under its heading — within the same room.

    `ranked` says the items are in order of relevance, best first: each note
    then gets NOTES_RANKED, and the budget runs out at the end that matters least.
    """
    if not items:
        return "(none)"
    # A question that narrowed to a handful of entries may quote them in full;
    # one that matched a whole list gets the gist of each.
    excerpt = NOTES_FEW if len(items) <= 3 else (NOTES_RANKED if ranked else NOTES_EACH)
    budget = NOTES_BUDGET
    omitted = 0
    lines = []
    for item in items:
        parts = [f"- [{item.type.value}] {external_title(item, item.title)}"]
        if item.due_at is not None:
            time_part = f" {item.due_at.strftime('%H:%M')}" if item.due_at.strftime("%H:%M") != "00:00" else ""
            parts.append(f"due {format_date(item.due_at)}{time_part}")
        if item.category:
            parts.append(f"category: {item.category}")
        if item.tags:
            parts.append("tags: " + ", ".join(item.tags))
        if item.priority is not None:
            parts.append(f"priority: {item.priority.value}")
        if include_status:
            parts.append("done" if item.done else "open")
        if include_created:
            parts.append(f"added {format_date(item.created_at)}")
        line = " | ".join(parts)
        if include_notes:
            notes = " ".join((item.notes or "").split())
            if notes:
                room = min(excerpt, budget)
                if room <= 1:
                    omitted += 1
                else:
                    passage = (passages or {}).get(item.id)
                    if passage:
                        # The chunk starts with the entry's own head line, which the data line already says.
                        body = " ".join(passage.split("\n", 1)[-1].split())
                        text = body if len(body) <= room else body[: room - 1] + "…"
                    else:
                        text = _excerpt(notes, room, keywords or [])
                    budget -= len(text)
                    line += f"\n  notes: {external_notes(item, text)}"
        lines.append(line)
    if omitted:
        lines.append(f"({omitted} more entries kept their notes out: no room in one answer)")
    return "\n".join(lines)


def _excerpt(notes: str, room: int, keywords: list[str]) -> str:
    """At most `room` characters of `notes`: the start, or — when the first
    searched word lies beyond it — a window that begins a quarter of the room
    before that word. A cut is marked with an ellipsis, which counts against
    the room, not on top of it."""
    if len(notes) <= room:
        return notes
    # The search's own rule: a short word only as a whole word, a "#tag" in the
    # tags and not in the text, case folded on the original string so no index
    # moves (review of E122).
    from guppi.services.query import word_pattern

    words = [k.strip() for k in keywords if k.strip() and not k.strip().startswith("#")]
    hits = sorted((match.start(), match.end()) for word in words if (match := word_pattern(word).search(notes)))
    if not hits or hits[0][1] <= room - 1:
        return notes[: room - 1] + "…"
    first = hits[0][0]
    start = max(1, first - room // 4)
    end = start + room - 1  # one character for the leading ellipsis
    if end < len(notes):
        return "…" + notes[start : end - 1] + "…"
    return "…" + notes[len(notes) - (room - 1):]


# How many days the "Verlauf" on the dashboard shows. A week is the span people
# actually look back over; further than that the review mode is the right tool.
def today_entries(now: datetime | None = None) -> dict[str, list[Item]]:
    """What came in today and what was finished today — the overview's cards.

    Only these two lists, not the day's changes the history also collects.
    Appointments a calendar subscription delivered do not count as new, for
    the same reason as in the history below.
    """
    now = now or datetime.now()
    start = datetime.combine(now.date(), time(0, 0))
    end = datetime.combine(now.date(), time(23, 59, 59))
    return {
        "created": [i for i in created_between(start, end) if not i.external_source],
        "done": done_between(start, end),
    }


HISTORY_DAYS = 7


def history(days: int = HISTORY_DAYS, now: datetime | None = None) -> list[dict]:
    """What came in and what was finished, day by day, newest first.

    Today is included, so a sync that just ran is visible immediately. Two
    things per day, and they are deliberately different questions: "created"
    is what the day brought, "done" is what it settled. An entry can be both —
    it was typed in the morning and ticked off at noon — which reads correctly as
    one entry in each list, because the two counts answer different questions.

    Appointments that a calendar subscription delivered are left out of
    "created": a first sync pulls a couple of hundred of them, and a history that
    says "193 added yesterday" would be describing the subscription, not the day.
    """
    now = now or datetime.now()
    days_out: list[dict] = []
    for offset in range(max(0, days)):
        day = now.date() - timedelta(days=offset)
        start = datetime.combine(day, time(0, 0))
        end = datetime.combine(day, time(23, 59, 59))
        created = [i for i in created_between(start, end) if not i.external_source]
        with session() as s:
            changed = list(
                s.scalars(
                    select(ItemEvent)
                    .where(ItemEvent.at >= start, ItemEvent.at <= end)
                    .order_by(ItemEvent.at)
                ).all()
            )
        days_out.append(
            {
                "day": day,
                "created": created,
                "done": done_between(start, end),
                "changed": changed,
            }
        )
    return days_out
