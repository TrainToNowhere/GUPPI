"""Spellings of one tag: found, merged on request, folded from then on.

The taxonomy folds a tag onto the one already in use only when both are
written the same way (`taxonomy.slug`). "kunde" and "kunden", "meeting" and
"meetings", "email" and "e-mail" stay two tags — and so two topics, two
search words, two halves of one thing. This module finds such pairs without a
model, by a deliberately plain rule: the same word with the hyphens taken out,
or one word plus a plural/inflection ending (-e, -n, -en, -s) of a stem of at
least four letters. "rag" and "rage" stay apart; "post" and "posten" would be
offered too, which is why nothing is merged on its own: the user decides.

A merge rewrites the tag on every entry (the archive too, so a search finds
one spelling everywhere) and is remembered as an alias in the setting
`tag_aliases`. `taxonomy.ensure_tags` applies the aliases, so the model can
write "Kunden" as often as it likes — the entry gets "kunde".
"""

from __future__ import annotations

import json
from collections import Counter

from sqlalchemy import select
from sqlalchemy import update as sql_update

from guppi.db.engine import session
from guppi.db.models import Item
from guppi.services import settings, taxonomy

SETTING = "tag_aliases"
# Suggestions the user said no to: each a sorted list of tag slugs. A group is
# not offered while all its spellings are in one declined set — a new spelling
# is news and brings it back (GUPPI entry 1411, E97).
DECLINED = "tag_variants_declined"
SUFFIXES = ("en", "n", "s", "e")
MIN_STEM = 4


def _plain(tag: str) -> str:
    return taxonomy.slug(tag).replace("-", "")


def _stems(slug: str) -> list[str]:
    plain = slug.replace("-", "")
    return [
        plain[: -len(suffix)]
        for suffix in SUFFIXES
        if plain.endswith(suffix) and len(plain) - len(suffix) >= MIN_STEM
    ]


def related(a: str, b: str) -> bool:
    """Are two tags spellings of one word?"""
    x, y = _plain(a), _plain(b)
    if not x or not y:
        return False
    return x == y or x in _stems(y) or y in _stems(x)


def aliases() -> dict[str, str]:
    try:
        value = json.loads(settings.get(SETTING) or "{}")
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}


def alias_list() -> list[dict]:
    """The remembered spellings, so the folding is never invisible."""
    return [{"variant": variant, "target": target} for variant, target in sorted(aliases().items())]


def forget(variant: str) -> bool:
    """Stop folding one spelling; the entries keep the tags they have."""
    known = aliases()
    key = taxonomy.slug(variant)
    if key not in known:
        return False
    del known[key]
    settings.set(SETTING, json.dumps(known, ensure_ascii=False, sort_keys=True))
    return True


def remember(variant: str, target: str) -> None:
    """Put one alias back without touching any entry — the undo of `forget`
    (a merge would rewrite entries and could change the target's spelling)."""
    key, goal = taxonomy.slug(variant), taxonomy.slug(target)
    if not key or not goal or key == goal:
        raise ValueError("an alias needs two different tags")
    known = aliases()
    known[key] = goal
    settings.set(SETTING, json.dumps(known, ensure_ascii=False, sort_keys=True))


def _declined() -> list[set[str]]:
    try:
        value = json.loads(settings.get(DECLINED) or "[]")
    except ValueError:
        return []
    return [set(map(str, group)) for group in value if isinstance(group, list)] if isinstance(value, list) else []


def _declined_key(tags: list[str]) -> list[str]:
    key = sorted({taxonomy.slug(tag) for tag in tags} - {""})
    if len(key) < 2:
        raise ValueError("a suggestion has at least two spellings")
    return key


def decline(tags: list[str]) -> None:
    """"These are different words": the group is not offered again. No entry
    and no alias is touched."""
    key = _declined_key(tags)
    known = [sorted(group) for group in _declined() if group != set(key)]
    settings.set(DECLINED, json.dumps(sorted([*known, key]), ensure_ascii=False))


def undecline(tags: list[str]) -> bool:
    """Take a decline back — the undo of `decline`."""
    key = set(_declined_key(tags))
    known = _declined()
    if key not in known:
        return False
    settings.set(DECLINED, json.dumps(sorted(sorted(group) for group in known if group != key), ensure_ascii=False))
    return True


def _counts() -> tuple[Counter, dict[str, str]]:
    """Entries per tag slug (archive included) and the spelling used most."""
    counts: Counter = Counter()
    spellings: dict[str, Counter] = {}
    with session() as s:
        for tags in s.scalars(select(Item.tags)).all():
            seen = set()
            for tag in tags or []:
                key = taxonomy.slug(tag)
                if not key or key in seen:
                    continue
                seen.add(key)
                counts[key] += 1
                spellings.setdefault(key, Counter())[tag.strip().lstrip("#")] += 1
    names = {key: min(c.items(), key=lambda pair: (-pair[1], pair[0]))[0] for key, c in spellings.items()}
    return counts, names


def groups() -> list[dict]:
    """Tags that are spellings of one word, the most used one as the target."""
    counts, names = _counts()
    placeholders = taxonomy.placeholder_tags()
    keys = sorted(key for key in counts if key not in placeholders)
    parent = {key: key for key in keys}

    def root(key: str) -> str:
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    by_plain: dict[str, str] = {}
    for key in keys:
        plain = key.replace("-", "")
        if plain in by_plain:
            parent[root(key)] = root(by_plain[plain])
        else:
            by_plain[plain] = key
    for key in keys:
        for stem in _stems(key):
            if stem in by_plain:
                parent[root(key)] = root(by_plain[stem])
    # A placeholder variant ("unsortierte") belongs to no group either.
    members: dict[str, list[str]] = {}
    for key in keys:
        if any(related(key, p) for p in placeholders):
            continue
        members.setdefault(root(key), []).append(key)

    declined = _declined()
    result = []
    for group in members.values():
        if len(group) < 2 or any(set(group) <= no for no in declined):
            continue
        ranked = sorted(group, key=lambda key: (-counts[key], len(key), key))
        target, rest = ranked[0], ranked[1:]
        result.append(
            {
                "target": names[target],
                "count": counts[target],
                "variants": [{"tag": names[key], "count": counts[key]} for key in rest],
            }
        )
    result.sort(key=lambda g: (-sum(v["count"] for v in g["variants"]) - g["count"], g["target"]))
    return result


def merge(target: str, variants: list[str]) -> int:
    """Write `target` wherever a variant stands; returns the entries changed."""
    goal = taxonomy.slug(target)
    drop = {taxonomy.slug(v) for v in variants} - {""}
    if not goal or not drop or goal in drop:
        raise ValueError("a merge needs a target and at least one other tag")
    spelling = target.strip().lstrip("#")
    changed = 0
    with session() as s:
        for item in s.scalars(select(Item)).all():
            tags = list(item.tags or [])
            if not any(taxonomy.slug(tag) in drop for tag in tags):
                continue
            result: list[str] = []
            for tag in tags:
                key = taxonomy.slug(tag)
                name = spelling if key in drop or key == goal else tag
                if taxonomy.slug(name) not in {taxonomy.slug(t) for t in result}:
                    result.append(name)
            # Tidying, not work: `updated_at` is written as itself, so the
            # merge wakes no sleeping topic (same trick as
            # items.set_archived_quietly).
            s.execute(
                sql_update(Item).where(Item.id == item.id).values(tags=result, updated_at=Item.updated_at)
            )
            changed += 1
    known = {k: v for k, v in aliases().items() if k != goal}
    known.update({key: goal for key in drop})
    # An alias that pointed at a variant now points at the target.
    known = {k: (goal if v in drop else v) for k, v in known.items()}
    settings.set(SETTING, json.dumps(known, ensure_ascii=False, sort_keys=True))
    return changed
