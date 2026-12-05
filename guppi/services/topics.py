"""The tags seen as topics: what grows, what fades, what fell asleep.

Entries that belong together share a tag (linked entries between them were
removed), so the tags are the only map of what the user is busy with — and no
view showed that map. This module reads it, without any model: per topic how
many entries arrived in the period and in the one before, how many were closed,
which other topics it is used together with, and when anything last happened.

Two lists come out of it. *Active* topics are the ones something happened to in
the period, ordered by how much. *Dormant* topics still have open entries, but
nothing was added, closed or changed for weeks — the things that quietly slid
out of view, as a group instead of one entry at a time (services/resurface.py
does the single entries).

Spellings fold onto one topic the way the taxonomy writes tags
(`taxonomy.slug`), and tags that are only ever used together ("website" and
"relaunch" on the same entries) are one topic under both names — two rows that
always say the same thing are one row. The placeholder tag an entry gets when nothing else fits is
no topic. Plans are containers and archived entries are put away — both stay
out, as everywhere in the statistics. So do the mirrors of a subscribed
calendar: they are imported in bulk, and their arrival is a sync, not
attention.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import median
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import items as items_service
from guppi.services import ics_sync, recurrence, tag_variants, taxonomy
from guppi.services.stats_period import CLOSABLE, Window, bucket_bounds, bucket_label, bucket_starts

# A topic is dormant after this many days without any activity.
DORMANT_DAYS = 21
ACTIVE_LIMIT = 24
DORMANT_LIMIT = 8
NEIGHBOUR_LIMIT = 3
# This many entries "updated" in the same minute are a bulk stamp, no activity.
# Measured on a real database: 897 of 1364 entries sat in six such minutes.
BULK_STAMP = 20
# Waiting times: a side needs this many entries, and this many topics are shown —
# all areas of a real organizer (25), in a card that scrolls (GUPPI entry 1412).
WAIT_MIN = 2
WAIT_LIMIT = 40
# The flow shows this many topics as their own stream; the rest is one band.
FLOW_TOPICS = 6

# The placeholder tag in every language: it says "no topic", so it is none.
_PLACEHOLDERS = taxonomy.placeholder_tags()


@dataclass
class _Topic:
    spellings: Counter = field(default_factory=Counter)
    created: int = 0
    created_prev: int = 0
    closed: int = 0
    open: int = 0
    sleeping: int = 0  # open and not waiting on purpose (_sleeps)
    last: datetime | None = None
    neighbours: Counter = field(default_factory=Counter)
    ids: set = field(default_factory=set)

    @property
    def name(self) -> str:
        # The spelling used most; ties go to the alphabetically first one.
        return min(self.spellings.items(), key=lambda pair: (-pair[1], pair[0]))[0]

    @property
    def trend(self) -> str:
        if self.created_prev == 0:
            return "new" if self.created else "steady"
        if self.created > self.created_prev:
            return "rising"
        if self.created < self.created_prev:
            return "falling"
        return "steady"


@dataclass
class _Group:
    """One or more tags with exactly the same entries: one topic."""

    keys: list[str]
    topic: _Topic  # the figures, equal for every tag of the group
    names: list[str]

    @property
    def name(self) -> str:
        return " · ".join(self.names)


def _between(value: datetime | None, start: datetime, end: datetime) -> bool:
    return value is not None and start <= value < end


def _keys(tags: list[str] | None) -> dict[str, str]:
    """slug → spelling of an entry's tags, without the placeholder."""
    result: dict[str, str] = {}
    for tag in tags or []:
        key = taxonomy.slug(tag)
        if key and key not in _PLACEHOLDERS and key not in result:
            result[key] = tag.strip().lstrip("#")
    return result


def _minute(moment: datetime | None) -> datetime | None:
    return moment.replace(second=0, microsecond=0) if moment is not None else None


def _rows() -> list[Item]:
    """The entries the topic views look at — one rule for every view and for
    letting go: not archived, no plan, no recurrence exception, no calendar
    mirror, no shopping (the user, 2026-12-02: a shopping list is no area of
    attention and its groceries are no topics — they have their own page)."""
    with session() as s:
        rows = [
            item
            for item in s.scalars(
                select(Item).where(
                    Item.archived_at.is_(None), Item.plan_kind.is_(None), Item.type != ItemType.SHOPPING_ITEM
                )
            ).all()
            if not recurrence.is_exception(item) and item.external_source != ics_sync.SOURCE
        ]
        s.expunge_all()
    return rows


def _sleeps(item: Item, now: datetime) -> bool:
    """Open and not waiting on purpose (review 2026-11-23): an entry due later
    or pushed away with "Später" is waiting for its moment, not forgotten."""
    if item.type not in CLOSABLE or item.done:
        return False
    if item.due_at is not None and item.due_at > now:
        return False
    return not (item.snoozed_until is not None and item.snoozed_until > now)


def _collect(win: Window, now: datetime | None = None) -> tuple[dict[str, _Topic], dict[int, tuple]]:
    now = now or datetime.now()
    rows = _rows()
    found: dict[str, _Topic] = defaultdict(_Topic)
    # When each entry arrived and, if it is done, when it was closed: the flow
    # places both in their bucket.
    # Per entry: created, closed (if done), open (closable, not done), category.
    moments_of: dict[int, tuple[datetime, datetime | None, bool, str | None]] = {
        item.id: (
            item.created_at, item.done_at if item.done else None, item.type in CLOSABLE and not item.done,
            item.category,
        )
        for item in rows
    }
    # A minute in which many entries were "updated" at once was bookkeeping
    # (the sync before E6, an import), not a person at work.
    per_minute = Counter(_minute(item.updated_at) for item in rows if item.updated_at is not None)
    for item in rows:
        keys = _keys(item.tags)
        updated = item.updated_at if per_minute[_minute(item.updated_at)] < BULK_STAMP else None
        moments = [m for m in (item.created_at, updated, item.done_at) if m is not None]
        latest = max(moments) if moments else None
        is_open = item.type in CLOSABLE and not item.done
        for key, spelling in keys.items():
            topic = found[key]
            topic.spellings[spelling] += 1
            topic.created += _between(item.created_at, win.start, win.end)
            topic.created_prev += _between(item.created_at, win.prev_start, win.start)
            topic.closed += bool(item.done) and _between(item.done_at, win.start, win.end)
            topic.open += is_open
            topic.sleeping += _sleeps(item, now)
            if latest is not None and (topic.last is None or latest > topic.last):
                topic.last = latest
            topic.neighbours.update(other for other in keys if other != key)
            topic.ids.add(item.id)
    return found, moments_of


def _groups(found: dict[str, _Topic]) -> tuple[list[_Group], dict[str, _Group]]:
    by_ids: dict[frozenset, list[str]] = defaultdict(list)
    for key in sorted(found):
        by_ids[frozenset(found[key].ids)].append(key)
    groups = [
        _Group(keys, found[keys[0]], sorted(found[key].name for key in keys))
        for keys in by_ids.values()
    ]
    return groups, {key: group for group in groups for key in group.keys}


def _neighbour_names(group: _Group, found: dict[str, _Topic], of: dict[str, _Group]) -> list[str]:
    shared: Counter = Counter()
    for key in group.keys:
        for other, count in found[key].neighbours.items():
            if other not in group.keys:
                # A neighbour group counts once per entry, not once per tag.
                shared[of[other].name] = max(shared[of[other].name], count)
    ranked = sorted(shared.items(), key=lambda pair: (-pair[1], pair[0]))
    return [name for name, _ in ranked[:NEIGHBOUR_LIMIT]]


def _flow(win: Window, active: list[_Group], moments_of: dict) -> dict:
    """How attention moved: per bucket of the period, the entries that arrived
    in or were closed under each of the busiest topics; the quieter ones share
    one band. An entry with two topics flows in both — the streams show
    attention, not a partition of the entries."""
    starts = bucket_starts(win)
    bounds = list(zip(starts, starts[1:] + [win.end]))

    def values(group: _Group) -> list[int]:
        counts = []
        for start, end in bounds:
            n = 0
            for item_id in group.topic.ids:
                created, closed, *_ = moments_of[item_id]
                n += _between(created, start, end) + _between(closed, start, end)
            counts.append(n)
        return counts

    shown, rest = active[:FLOW_TOPICS], active[FLOW_TOPICS:]
    other = [0] * len(bounds)
    for group in rest:
        other = [a + b for a, b in zip(other, values(group))]
    return {
        "buckets": [start.isoformat() for start in starts],
        "series": [{"tag": g.name, "search": g.names[0], "values": values(g)} for g in shown],
        "other": other,
        "other_topics": len(rest),
    }


def _flow_categories(win: Window, moments_of: dict) -> dict:
    """The coarse lens of the flow: the same buckets, by category instead of
    tag. Measured on a real database, the six busiest tags held 15 % of the
    movement and the six busiest categories 41 % — a long tail of tags needs
    the fixed list of areas for the picture, and the tags for the detail.
    Entries without a category are counted apart, not drawn."""
    starts = bucket_starts(win)
    bounds = list(zip(starts, starts[1:] + [win.end]))
    per: dict[str | None, list[int]] = defaultdict(lambda: [0] * len(bounds))
    for created, closed, _, category in moments_of.values():
        for index, (start, end) in enumerate(bounds):
            per[category][index] += _between(created, start, end) + _between(closed, start, end)
    uncategorised = per.pop(None, [0] * len(bounds))
    ranked = sorted(((name, values) for name, values in per.items() if sum(values)), key=lambda p: (-sum(p[1]), p[0]))
    shown, rest = ranked[:FLOW_TOPICS], ranked[FLOW_TOPICS:]
    other = [0] * len(bounds)
    for _, values in rest:
        other = [a + b for a, b in zip(other, values)]
    return {
        "buckets": [start.isoformat() for start in starts],
        "series": [{"tag": name, "search": name, "values": values} for name, values in shown],
        "other": other,
        "other_topics": len(rest),
        "uncategorised": uncategorised,
    }


def _waiting(win: Window, units: list[tuple[str, str, set]], moments_of: dict, now: datetime) -> list[dict]:
    """How long intentions wait, per unit (a topic or an area, given as name,
    search word and entry ids): the median days from capture to done of what
    was closed in the period, and the median age of what is open now. A median
    of one is an anecdote, so a side needs two entries; a unit with neither
    side is left out. Longest wait first."""
    rows = []
    for name, search, ids in units:
        done, open_ = [], []
        for item_id in ids:
            created, closed, is_open, _ = moments_of[item_id]
            if closed is not None and _between(closed, win.start, win.end):
                done.append((closed - created).total_seconds() / 86400)
            elif is_open:
                open_.append((now - created).total_seconds() / 86400)
        done_days = round(median(done)) if len(done) >= WAIT_MIN else None
        open_days = round(median(open_)) if len(open_) >= WAIT_MIN else None
        if done_days is None and open_days is None:
            continue
        rows.append(
            {
                "tag": name,
                "search": search,
                "done_days": done_days,
                "done_count": len(done),
                "open_days": open_days,
                "open_count": len(open_),
            }
        )
    rows.sort(key=lambda r: (-max(r["done_days"] or 0, r["open_days"] or 0), r["tag"]))
    return rows[:WAIT_LIMIT]


def _area_units(moments_of: dict) -> list[tuple[str, str, set]]:
    ids: dict[str, set] = defaultdict(set)
    for item_id, (_, _, _, category) in moments_of.items():
        if category:
            ids[category].add(item_id)
    return [(name, name, members) for name, members in sorted(ids.items())]


def _dormant(groups: list[_Group], now: datetime) -> list[_Group]:
    found = [
        group
        for group in groups
        if group.topic.sleeping and group.topic.last is not None
        and (now - group.topic.last).days >= DORMANT_DAYS
    ]
    found.sort(key=lambda g: (-g.topic.sleeping, g.topic.last, g.name))
    return found


def _buckets(win: Window, groups: list[_Group], dormant: list[_Group], moments_of: dict, now: datetime) -> list[dict]:
    """The three key figures per bucket, for the line in each tile.

    * `active` — topics with an entry captured or closed in the bucket;
    * `new` — the period's new topics (the key figure's rule: something
      captured in the period, nothing in the one before), each in the bucket
      its first entry of the period arrived in — so the line adds up to the
      key figure. The same rule per bucket gave other numbers than the tile
      beside it (week-new is not month-new), which reads as a contradiction;
    * `dormant` — how many of today's sleepers already slept at the bucket's
      end (asleep from their last activity + DORMANT_DAYS). Whether a topic slept
      on a past day depends on edits and snoozes the database keeps no history
      of; when today's sleepers fell asleep it knows exactly, and the last
      point is the key figure.
    """
    times = {
        id(group): (
            [moments_of[i][0] for i in group.topic.ids],
            [moments_of[i][1] for i in group.topic.ids if moments_of[i][1] is not None],
        )
        for group in groups
    }
    asleep_from = [group.topic.last + timedelta(days=DORMANT_DAYS) for group in dormant]
    first_new = [
        min(moment for moment in times[id(group)][0] if _between(moment, win.start, win.end))
        for group in groups
        if group.topic.trend == "new"
    ]
    rows = []
    for start, end in bucket_bounds(win):
        active = 0
        for group in groups:
            created, closed = times[id(group)]
            active += any(_between(moment, start, end) for moment in created + closed)
        rows.append({
            "label": bucket_label(win, start),
            "start": start.isoformat(),
            "active": active,
            "new": sum(_between(moment, start, end) for moment in first_new),
            "dormant": sum(moment <= min(end, now) for moment in asleep_from),
        })
    return rows


def _dormant_row(group: _Group, found: dict, of: dict, now: datetime) -> dict:
    return {
        "tag": group.name,
        "search": group.names[0],
        "open": group.topic.sleeping,
        "quiet_days": (now - group.topic.last).days,
        "last": group.topic.last.isoformat(timespec="minutes"),
        "neighbours": _neighbour_names(group, found, of),
    }


def dormant_of_the_day(now: datetime | None = None) -> dict | None:
    """One topic that fell asleep, for the overview's reminders — or None.

    The overview is looked at every day; the whole list of sleeping topics
    belongs to the statistics, the overview gets one, quietly. It turns once a
    day, computed from the date like the reminders' own pick, so it is the same
    in every tab and after a restart, and every sleeping topic gets its day.
    """
    now = now or datetime.now()
    # Asked on every overview load: computed once per day and data state
    # (review 2026-11-23), the state read from one cheap aggregate query.
    key = (now.date(), _fingerprint())
    if _DAY_CACHE.get("key") == key:
        return _DAY_CACHE["value"]
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    # The window only feeds the activity figures, which this does not use.
    found, _ = _collect(Window("day", day, day + timedelta(days=1), day), now)
    groups, of = _groups(found)
    sleeping = sorted(_dormant(groups, now), key=lambda g: g.name)
    value = _dormant_row(sleeping[now.date().toordinal() % len(sleeping)], found, of, now) if sleeping else None
    _DAY_CACHE.update(key=key, value=value)
    return value


_DAY_CACHE: dict = {}


def _fingerprint() -> tuple:
    """Changes whenever anything the topic of the day depends on changes:
    entries added, edited, done, archived or restored (also quietly), tags
    rewritten by a merge, snoozes."""
    with session() as s:
        return tuple(
            s.execute(
                select(
                    func.count(Item.id),
                    func.count(Item.archived_at),
                    func.max(Item.updated_at),
                    func.max(Item.done_at),
                    func.max(Item.snoozed_until),
                    func.sum(func.length(Item.tags)),
                )
            ).one()
        )


def topics(win: Window, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    found, moments_of = _collect(win, now)
    groups, of = _groups(found)

    active = [group for group in groups if group.topic.created or group.topic.closed]
    active.sort(key=lambda g: (-(g.topic.created + g.topic.closed), g.name))

    dormant = _dormant(groups, now)

    return {
        "kpis": {
            "active": len(active),
            "new": sum(group.topic.trend == "new" for group in active),
            "dormant": len(dormant),
        },
        "active": [
            {
                "tag": group.name,
                "search": group.names[0],
                "created": group.topic.created,
                "created_prev": group.topic.created_prev,
                "closed": group.topic.closed,
                "open": group.topic.open,
                "trend": group.topic.trend,
                "neighbours": _neighbour_names(group, found, of),
            }
            for group in active[:ACTIVE_LIMIT]
        ],
        "dormant": [_dormant_row(group, found, of, now) for group in dormant[:DORMANT_LIMIT]],
        "buckets": _buckets(win, groups, dormant, moments_of, now),
        "flow": _flow(win, active, moments_of),
        "flow_categories": _flow_categories(win, moments_of),
        "waiting": _waiting(win, [(g.name, g.names[0], g.topic.ids) for g in groups], moments_of, now),
        # The same by area: on a real database the tags gave rows of two or
        # three entries, the categories rows of up to sixty.
        "waiting_categories": _waiting(win, _area_units(moments_of), moments_of, now),
        # Spellings of one tag, offered for merging (services/tag_variants.py).
        "variants": tag_variants.groups(),
        # The spellings folded since a merge, each of which can be forgotten.
        "aliases": tag_variants.alias_list(),
    }


def let_go(tag: str, now: datetime | None = None) -> list[int]:
    """Archive the sleeping entries of a topic; returns their ids for an undo.

    The answer to a topic that fell asleep, as a group: what sleeps under it
    goes to the archive in one move — not deleted, a restore brings every
    entry back. Exactly the entries the dialog counted: the same rows as every
    topic view (`_rows`) and the same rule (`_sleeps`), so an entry due later,
    snoozed, a note or an appointment stays.
    """
    now = now or datetime.now()
    # Putting away is not activity on the topic: the moment each entry was
    # last touched stays, so an undo leaves it exactly as asleep as it was.
    return [item_id for item_id in _sleeping_ids(tag, now) if items_service.set_archived_quietly(item_id, True)]


def _sleeping_ids(tag: str, now: datetime) -> list[int]:
    """The entries a gesture on a sleeping topic acts on — one rule for all of them."""
    key = taxonomy.slug(tag)
    if not key:
        return []
    return [item.id for item in _rows() if _sleeps(item, now) and key in _keys(item.tags)]


def answer(tag: str, action: str, now: datetime | None = None) -> list[dict]:
    """"Erledigt" or "Später" for a topic that fell asleep, as for one entry.

    The overview's reminders offer done and later on every entry; a sleeping
    topic stood there with "let go" only (GUPPI entry 1410). The same entries
    as `let_go`, the same answers as `selection` — each with the state its
    undo writes back (`items.restore_answer_state`), so the topic falls asleep
    again exactly as it was.
    """
    from guppi.services import selection

    handlers = {"done": selection.done, "later": selection.later}
    handler = handlers.get(action)
    if handler is None:
        raise ValueError(f"unknown answer: {action}")
    now = now or datetime.now()
    answered = []
    for item_id in _sleeping_ids(tag, now):
        item = items_service.get(item_id)
        if item is None:
            continue
        before = {
            key: (value.isoformat() if isinstance(value, datetime) else value)
            for key, value in items_service.answer_state(item).items()
        }
        handler(item_id, now) if action == "later" else handler(item_id)
        answered.append({"id": item_id, "before": before})
    return answered
