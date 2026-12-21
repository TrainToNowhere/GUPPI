"""Capture processing pipeline (§5): router → small single-purpose calls.

Stage 1 classifies the input (new items / commands / question). Stage 2 runs
one small schema-constrained call per aspect. Command targets are resolved
hybrid: deterministic full-text search first, a tiny selection call only when
several candidates remain. Commands are applied only on a sure hit
(lesson learned #5); everything else is reported as unresolved.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, time, timedelta
from typing import Callable

from sqlalchemy import String, cast, or_, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority
from guppi.llm import prompts
from guppi.llm.client import LlmClient
from guppi.i18n import t
from guppi.llm.schemas import (
    AskQuery,
    ParsedCommand,
    ParsedCommands,
    ParsedItem,
    ParsedItems,
    ResearchNeed,
    ResearchQuery,
    RouterResult,
    Selection,
    parsed_items_schema,
)
from guppi.services import agenda, cues
from guppi.services import items as items_service
from guppi.services import planner
from guppi.services import query as entry_query
from guppi.services import research
from guppi.services import taxonomy
from guppi.services import settings
from guppi.services import shopping, shopping_from

# "#kunde" in a question is a tag the user typed — unambiguous, so it does not
# need a model to read it. Word characters plus what tags are made of; the hash
# has to start a word, so "C#" in a sentence does not turn into a tag search.
HASHTAG = re.compile(r"(?<!\w)#(\w[\w+.-]*)")

MAX_PAST = timedelta(days=366)
MAX_FUTURE = timedelta(days=5 * 366)
MAX_SELECTION_CANDIDATES = 10


DEFAULT_REVIEW_SPAN = timedelta(days=7)
# Outcomes of a single command, see Pipeline._apply_command.
APPLIED = "applied"
NO_TARGET = "no_target"
INVALID = "invalid"

# Commands that must never be re-read as "then it is a new entry": an entry
# that is to be deleted or ticked off is by definition not one to create.
RESCUE_EXEMPT_ACTIONS = frozenset({"DELETE", "COMPLETE"})


def _model() -> str:
    """The standard model; unset, the one colibri has loaded (a server holds one). The phone has no colibri: the
    cloud client names its own model (E169)."""
    from guppi import device
    from guppi.llm import colibri

    if device.on_android():
        return settings.get("model_standard") or ""
    return settings.get("model_standard") or colibri.served_model()


def _quality_model() -> str:
    return settings.get("model_quality") or _model()


# The rescue's second ask: the change it saw has no target, so what remains
# is what the input says as something new.
NOTHING_MATCHED = (
    "\nNo existing entry matches this input, so it changes nothing. Record what it says as new entries"
    " (changes_existing and asks_question false)."
)


def _router_model() -> str:
    """Stage 1 may run on a smaller model than the extraction it routes to."""
    return settings.get("model_router") or _model()


# The question itself says it is about a tag ("mit dem Tag Meeting", "tagged X").
_TAG_WORD = re.compile(r"\b(?:tags?|getaggt|getagged|tagged|schlagw(?:ort|örter|orte))\b", re.IGNORECASE)


def _hashtags(text: str) -> list[str]:
    """The tags the user wrote as "#kunde" — without the hash."""
    # A sentence ends in a full stop, a tag does not: "…#support." is a tag.
    return [match.group(1).rstrip(".-") for match in HASHTAG.finditer(text or "")]


def _tag_of(word: str) -> str:
    return word.strip().lstrip("#").casefold()


def _merge_tags(from_model: list[str], typed: list[str]) -> list[str]:
    tags = {tag.strip().lstrip("#").casefold(): tag.strip().lstrip("#") for tag in [*from_model, *typed]}
    return sorted(tags.values(), key=str.casefold)


# Numbers are what a smoothed text loses first and notices last: "8 %" becomes
# "some discount", "4488" disappears behind "die Rechnung". Smoothing is allowed
# to rewrite a sentence, not to lose a figure — so the figures are checked.
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def lost_numbers(raw_text: str, output: str) -> list[str]:
    """Numbers of the input that stand nowhere in the output.

    Deliberately forgiving about *how* a number is written — "40.000", "40000"
    and the parts of a date all count as present, because a smoothed sentence may
    write it either way. What it does not forgive is a figure that is simply gone.
    """
    lost = []
    for match in NUMBER.findall(raw_text or ""):
        variants = {match, match.replace(".", "").replace(",", "")}
        variants |= set(re.split(r"[.,]", match))
        if not any(variant and variant in output for variant in variants):
            lost.append(match)
    return lost


# A URL has no smoother form: the model copies it or drops it, and it drops it
# often ("siehe Bild" instead of the address). Unlike a number, a lost URL needs
# no second model call — the address is known, so it is put back in code.
URL = re.compile(r"https?://\S+")
_URL_TRAIL = ".,;:!?'\"]}>"


def _urls(text: str) -> list[str]:
    """The URLs of a text, without the punctuation of the sentence around them."""
    found = []
    for match in URL.findall(text or ""):
        url = match
        while url and (url[-1] in _URL_TRAIL or (url[-1] == ")" and url.count(")") > url.count("("))):
            url = url[:-1]
        if url not in found:
            found.append(url)
    return found


def lost_urls(raw_text: str, output: str) -> list[str]:
    """URLs of the input that stand nowhere in the output, each once."""
    return [url for url in _urls(raw_text) if url not in (output or "")]


def _keep_urls(raw_text: str, parsed: ParsedItems) -> None:
    """Append the URLs the extraction dropped to the notes, one per line.

    They go to the first entry: which of several entries a link belonged to is
    exactly what the model did not say, and the first is where a capture's main
    subject stands. Image URLs need nothing extra — the markdown rendering shows
    a bare link to an image file as the image.
    """
    if not parsed.items:
        return
    missing = lost_urls(raw_text, _fields_of(parsed))
    if not missing:
        return
    first = parsed.items[0]
    first.notes = "\n\n".join(part for part in (first.notes or "", *missing) if part.strip())


# A sentence ends at . ! ? followed by space — but not after a digit, where the
# dot belongs to a date or an ordinal ("bis 17. April").
_SENTENCE_END = re.compile(r"(?<=[^\d\s][.!?])\s+|\n+")
_WORD = re.compile(r"\w{4,}")


# Dictation has few full stops: a "sentence" of a spoken capture runs for
# hundreds of characters (median 378 on the measured machine). Around a figure
# this many words on either side say what it was.
CONTEXT_WORDS = 10


def _number_pattern(number: str) -> re.Pattern:
    return re.compile(rf"(?<![\d.,]){re.escape(number)}(?!\d)")


def _fragments(raw_text: str, missing: list[str]) -> list[str]:
    """The words around each lost figure, overlapping windows merged, cut
    ends marked with "…"."""
    spans: dict[int, list[list[int]]] = {}
    sentences = [part.strip() for part in _SENTENCE_END.split(raw_text or "") if part.strip()]
    for number in missing:
        pattern = _number_pattern(number)
        for index, sentence in enumerate(sentences):
            words = sentence.split()
            hits = [i for i, word in enumerate(words) if pattern.search(word)]
            if hits:
                spans.setdefault(index, []).append(
                    [max(0, hits[0] - CONTEXT_WORDS), min(len(words), hits[0] + CONTEXT_WORDS + 1)]
                )
                break
    result = []
    for index in sorted(spans):
        words = sentences[index].split()
        merged: list[list[int]] = []
        for start, end in sorted(spans[index]):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        for start, end in merged:
            text = " ".join(words[start:end])
            result.append(("… " if start else "") + text + (" …" if end < len(words) else ""))
    return result


def _keep_numbers(raw_text: str, parsed: ParsedItems, missing: list[str]) -> list[str]:
    """Put the figures back that the model dropped even after the repair.

    Measured (2026-11-23, one machine): the repair round failed in at least 25
    of 42 runs, at two to four minutes each, and the figure stayed lost. A
    third round would fail the same way; the app knows the figure and the
    words around it, so — like a lost URL — it puts them into the notes
    verbatim, as a quote: unpolished, but complete. Each fragment goes to the
    entry whose title and notes share the most words with it (the first entry
    on a tie). Returns the figures that are still missing afterwards.
    """
    if not parsed.items:
        return list(missing)
    fragments = _fragments(raw_text, missing)
    for fragment in fragments:
        words = {w.casefold() for w in _WORD.findall(fragment)}

        def overlap(item: ParsedItem) -> int:
            return len(words & {w.casefold() for w in _WORD.findall(f"{item.title} {item.notes or ''}")})

        target = max(parsed.items, key=overlap)  # max keeps the first on a tie
        target.notes = "\n\n".join(part for part in (target.notes or "", f"> {fragment}") if part.strip())
    # Returned so the caller can say which figures are still lost.
    return lost_numbers(raw_text, _fields_of(parsed))


def _fields_of(parsed: ParsedItems) -> str:
    """Everything the extraction produced that a number could have ended up in."""
    parts: list[str] = []
    for item in parsed.items:
        parts += [item.title, item.notes or "", item.due_date or "", item.due_time or "",
                  item.end_date or "", item.end_time or ""]
    return " ".join(parts)


def _user_message(raw_text: str, now: datetime) -> str:
    """The user turn for a structured call.

    Deliberately without a list of the tags already in use: measured against
    qwen3.5:4b, showing it made the model pick one from the list instead of
    naming the topic (the same tag for every capture). What it names is
    normalised onto the existing spelling in _apply_items, which is where reuse
    belongs — in the app, not in the model's field of view. The category list
    is a different thing — a handful of general areas to choose from, not the
    projects in use — and goes in through _category_line where it is asked for.
    """
    return f"{prompts.current_date_line(now)}\nInput: {raw_text}"


def _category_line() -> str:
    """The categories the model picks from, for the calls that file an entry.

    Appointments have a list of their own (the user, 2026-12-02); the line
    names it only for the parse call, whose schema allows both lists.
    """
    return "Categories: " + ", ".join(taxonomy.categories()) + "\n"


def _appointment_category_line() -> str:
    return "Appointment categories: " + ", ".join(taxonomy.categories(taxonomy.APPOINTMENT)) + "\n"


def _context_block(context: list[Item]) -> str:
    """The entries the user attached to the message, for the prompt.

    Empty without an attachment, so the prompts of a plain message stay as
    they were measured.
    """
    if not context:
        return ""
    return (
        "\nAttached entries (the user attached these to the message; it is about them):\n"
        + agenda.format_items(context, include_status=True, include_created=True, include_notes=True)
        + "\n"
    )


# A date only counts when the user actually wrote one. The model gets the
# current date and the next date of every weekday to resolve a wording it was
# given — measured against qwen3.5:4b, it also treated that list as an
# invitation to give undated entries the next day as a due date.
_TEMPORAL_WORDS = (
    r"heute|morgen|übermorgen|uebermorgen|gestern|vorgestern|"
    r"today|tomorrow|yesterday|tonight|"
    r"montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonnabend|sonntag|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"januar|februar|märz|maerz|april|mai|juni|juli|august|september|oktober|november|dezember|"
    r"january|february|march|april|may|june|july|august|september|october|november|december|"
    r"täglich|taeglich|wöchentlich|woechentlich|monatlich|"
    r"jeden\s+tag|jede\s+woche|every\s+day|every\s+week|"
    r"diese[rmn]?\s+woche|nächste[rmn]?\s+woche|naechste[rmn]?\s+woche|"
    r"kommende[rmn]?\s+woche|this\s+week|next\s+week|"
    r"wochenende|weekend|monatsende|monatsanfang"
)
# "in drei Tagen", "in einer Woche", "in 2 months": a date counted from today. The number comes as digits or as a
# word; the app counts it itself (E77) — the guard below once knew only the digits and dropped the model's date.
_COUNTS = {
    "ein": 1, "einem": 1, "einer": 1, "einen": 1, "a": 1, "one": 1,
    "zwei": 2, "two": 2, "drei": 3, "three": 3, "vier": 4, "four": 4, "fünf": 5, "fuenf": 5, "five": 5,
    "sechs": 6, "six": 6, "sieben": 7, "seven": 7, "acht": 8, "eight": 8, "neun": 9, "nine": 9,
    "zehn": 10, "ten": 10, "elf": 11, "zwölf": 12, "zwoelf": 12,
}
_RELATIVE = re.compile(
    r"\bin\s+(\d{1,3}|" + "|".join(_COUNTS) + r")\s+"
    r"(tag(?:en)?|woche(?:n)?|monat(?:en)?|day(?:s)?|week(?:s)?|month(?:s)?)\b",
    re.IGNORECASE,
)
_TEMPORAL = re.compile(
    rf"\b(?:{_TEMPORAL_WORDS})\b"
    r"|\b\d{4}-\d{2}-\d{2}\b"
    r"|\b\d{1,2}\.\d{1,2}\.\d{2,4}\b"
    r"|\b(?:am|bis|ab|vom|zum)\s+\d{1,2}\.\d{1,2}\.?"
    r"|\b\d{1,2}:\d{2}\b"
    r"|\b\d{1,2}\s*(?:uhr|h)\b"
    r"|\bum\s+\d{1,2}\b"
    r"|" + _RELATIVE.pattern,
    re.IGNORECASE,
)


def _has_temporal_reference(text: str) -> bool:
    """Did the user actually mention a date or a time?"""
    return bool(_TEMPORAL.search(text or ""))


def _counted_date(text: str, now: datetime) -> str | None:
    """The date of the one "in N Tagen/Wochen/Monaten" of the text; none, or two, give None."""
    found = _RELATIVE.findall(text or "")
    if len(found) != 1:
        return None
    number, unit = found[0]
    count = int(number) if number.isdigit() else _COUNTS[number.casefold()]
    unit = unit.casefold()
    if unit.startswith(("tag", "day")):
        return (now.date() + timedelta(days=count)).isoformat()
    if unit.startswith(("woche", "week")):
        return (now.date() + timedelta(weeks=count)).isoformat()
    month = now.month - 1 + count
    year, month = now.year + month // 12, month % 12 + 1
    last = (datetime(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
    return now.date().replace(year=year, month=month, day=min(now.day, last)).isoformat()


def _count_date(parsed: ParsedItems, raw_text: str, now: datetime) -> None:
    """One entry and one "in drei Tagen": the app counts the date, not the model (E77). With several entries it is
    the model's call which one the date belongs to; a series keeps its own schedule."""
    if len(parsed.items) != 1 or parsed.items[0].recurrence:
        return
    due = _counted_date(raw_text, now)
    if due is not None:
        parsed.items[0].due_date = due


def _resolve_due(due_date: str | None, due_time: str | None, now: datetime) -> tuple[datetime | None, bool]:
    """Combine model-provided date/time strings. Returns (value, plausible) — plausible within a year before and
    five years after `now`, the moment the input is read at."""
    if not due_date:
        return None, True
    try:
        day = datetime.strptime(due_date, "%Y-%m-%d").date()
        clock = datetime.strptime(due_time, "%H:%M").time() if due_time else time(0, 0)
    except ValueError:
        return None, False
    value = datetime.combine(day, clock)
    if value < now - MAX_PAST or value > now + MAX_FUTURE:
        return value, False
    return value, True


def _span(item: ParsedItem, due_at: datetime | None) -> tuple[datetime | None, bool]:
    """The end and the all-day flag of an appointment, from what the user said.

    Whole days ("Urlaub 04. - 08.10.", the user 2026-12-02) are stored the way a
    calendar import stores them (ics_sync._end): all day, the end exclusive —
    the morning after the last day. A time span ("15-18 uhr") ends at its end
    time, on the end date or the start's; an end at or before the start on the
    same day is the next day ("12-00 uhr" ends at midnight, a night shift in
    the morning). A task's date is a deadline, not a span; an end time without
    a start time, or an end before the start, is dropped.
    """
    if item.type != ItemType.APPOINTMENT.value or due_at is None:
        return None, False
    try:
        last = datetime.strptime(item.end_date, "%Y-%m-%d") if item.end_date else None
        until = datetime.strptime(item.end_time, "%H:%M").time() if item.end_time else None
    except ValueError:
        return None, False
    if item.due_time:
        if until is None:
            return None, False
        end = datetime.combine((last or due_at).date(), until)
        if last is None and end <= due_at:
            end += timedelta(days=1)
        return (end, False) if end > due_at else (None, False)
    if last is None:
        return (due_at + timedelta(days=1), True) if item.all_day else (None, False)
    if last < due_at:
        return None, False
    return last + timedelta(days=1), True


WEEKDAY_INDEX = {
    "montag": 0, "monday": 0,
    "dienstag": 1, "tuesday": 1,
    "mittwoch": 2, "wednesday": 2,
    "donnerstag": 3, "thursday": 3,
    "freitag": 4, "friday": 4,
    "samstag": 5, "sonnabend": 5, "saturday": 5,
    "sonntag": 6, "sunday": 6,
}
GERMAN_HOURS = {
    "ein": 1, "eins": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5,
    "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12,
    "zwoelf": 12,
}
_WEEKLY = re.compile(
    r"\b(?:jeden|jede\s+woche\s+(?:am\s+)?|every)\s+(?:(zweiten|second|2\.?)\s+)?"
    r"(montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonnabend|sonntag|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.IGNORECASE,
)
_DAILY = re.compile(r"\b(?:jeden\s+tag|täglich|taeglich|every\s+day)\b", re.IGNORECASE)
_DAILY_2 = re.compile(r"\b(?:jeden\s+zweiten\s+tag|every\s+other\s+day)\b", re.IGNORECASE)
_TIME = re.compile(
    r"\b(?:um\s+)?(\d{1,2}|[a-zäöüß]+)(?::(\d{2}))?\s*uhr\b"
    r"(?:\s*(morgens|vormittags|mittags|nachmittags|abends|nachts))?",
    re.IGNORECASE,
)


def _recurrence_from_text(text: str) -> tuple[str | None, int | None]:
    """A rule the user plainly wrote, independent of what the model returned."""
    match = _WEEKLY.search(text or "")
    if match:
        step = 2 if match.group(1) else 1
        return f"weekly:{step}", WEEKDAY_INDEX[match.group(2).casefold()]
    if _DAILY_2.search(text or ""):
        return "daily:2", None
    if _DAILY.search(text or ""):
        return "daily:1", None
    if re.search(r"\b(?:wöchentlich|woechentlich|weekly)\b", text or "", re.IGNORECASE):
        return "weekly:1", None
    if re.search(r"\b(?:monatlich|monthly)\b", text or "", re.IGNORECASE):
        return "monthly_date", None
    return None, None


# "Kickoff Donnerstag 15 Uhr, vorher noch das Angebot kalkulieren": the task
# belongs before the appointment of the same sentence. The small model leaves
# it undated (found by using the app, 2026-11-23).
_BEFORE = re.compile(r"\b(?:vorher|davor|zuvor|bis\s+dahin|before\s+that|beforehand)\b", re.IGNORECASE)
_ANCHORED_TYPES = ("TASK", "IDEA", "GOAL", "SHOPPING_ITEM")


def _anchor_before(parsed: ParsedItems, raw_text: str) -> None:
    """Undated entries named in the clause that says "vorher" get the moment of
    the sentence's one dated appointment. With two appointments it is open
    which one is meant, and an entry with a date of its own keeps it."""
    if not _BEFORE.search(raw_text or ""):
        return
    dated = [item for item in parsed.items if item.type == "APPOINTMENT" and item.due_date]
    if len(dated) != 1:
        return
    anchor = dated[0]
    candidates = [
        item for item in parsed.items
        if item.type in _ANCHORED_TYPES and not item.due_date and not item.recurrence
    ]
    # "vorher" belongs to its own clause, not to the whole dictation: only the
    # entries named there are meant ("…, vorher Angebot kalkulieren. Außerdem
    # Steuererklärung" leaves the tax return undated; review 2026-11-23).
    clause = next(
        (part for part in re.split(r"[.;!?]+|\baußerdem\b|\bausserdem\b|\balso\b", raw_text, flags=re.IGNORECASE)
         if _BEFORE.search(part)),
        "",
    )
    clause_words = {word.casefold() for word in re.findall(r"\w{4,}", clause)}
    for item in candidates:
        if {word.casefold() for word in re.findall(r"\w{4,}", item.title)} & clause_words:
            item.due_date, item.due_time = anchor.due_date, anchor.due_time


# "Milch, Eier und Brot kaufen" is three things to tick off, not one; the small
# model returns one item with the whole sentence (found by using the app).
_BUY_VERB = re.compile(r"\s+(?:kaufen|besorgen|holen|mitbringen|einkaufen|buy|get|pick\s+up)\s*$", re.IGNORECASE)
# English puts the verb first: "Buy coffee, butter and apples".
_BUY_VERB_FIRST = re.compile(r"^(?:buy|get|pick\s+up)\s+", re.IGNORECASE)
# A comma between digits is a decimal ("1,5 Liter"), and "&" is part of names
# ("Ben & Jerry's") — neither separates a list (review 2026-11-23).
# ", and" / ", und" (a comma before the last part) is one separator, not a comma and a part "and apples" (E78).
_LIST_SEPARATOR = re.compile(r"\s*(?:(?<!\d),(?!\d)(?:\s*(?:und|and)\s+)?|;|\s+und\s+|\s+and\s+)\s*", re.IGNORECASE)
_BINDS_ALL = re.compile(r"\b(?:für|fuer|for|zum|zur)\b", re.IGNORECASE)
MAX_SHOPPING_PART_WORDS = 3


def _split_shopping(parsed: ParsedItems) -> None:
    """One shopping item per thing in an enumeration. Conservative on purpose:
    every part short (three words at most), and no "für"/"for", which binds
    the parts into one thing ("Geschenk für Anna und Tom")."""
    result: list[ParsedItem] = []
    for item in parsed.items:
        parts: list[str] = []
        if item.type == "SHOPPING_ITEM" and not _BINDS_ALL.search(item.title):
            body = _BUY_VERB_FIRST.sub("", _BUY_VERB.sub("", item.title.strip()))
            parts = [part.strip(" .") for part in _LIST_SEPARATOR.split(body) if part.strip(" .")]
        if (
            len(parts) >= 2
            and all(len(part.split()) <= MAX_SHOPPING_PART_WORDS for part in parts)
            and not any(part.replace(",", "").replace(".", "").isdigit() for part in parts)
        ):
            for index, part in enumerate(parts):
                # Not the whole list's tags: which tag belongs to which part is
                # unknown ("obst" on the coffee); the taxonomy derives them
                # from each part's own title, as for any entry without tags.
                # The notes stand once, on the first part, not on every one.
                result.append(item.model_copy(update={
                    "title": part[0].upper() + part[1:], "tags": [], "notes": item.notes if index == 0 else None,
                }))
        else:
            result.append(item)
    parsed.items = result


# "aufgaben lot: - a - b - c" or "aufgaben lot: a; b; c" is one task per part (task 1638): the model wrote one
# note "Probleme im Chat-App-Client" for three. The plural that names tasks, a colon, then bullets or semicolons.
_TASK_LIST_HEAD = re.compile(r"^\s*(?:aufgaben|tasks|todos)\b[^:\n]{0,40}:\s*", re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:[-*•–]|\d+[.)])\s+(?P<text>.+?)\s*$")


def _listed_parts(raw_text: str) -> list[str]:
    """The parts of a task list, or [] when the input is no list of tasks."""
    head = _TASK_LIST_HEAD.match(raw_text)
    if head is None:
        return []
    body = raw_text[head.end():]
    bullets = [m.group("text") for line in body.splitlines() if (m := _BULLET.match(line))]
    parts = bullets if len(bullets) >= 2 else [part for part in body.split(";")]
    parts = [part.strip(" \t\n.") for part in parts if part.strip(" \t\n.")]
    return parts if len(parts) >= 2 else []


def _list_hint(parts: list[str]) -> str:
    return (
        f"\nThe input lists {len(parts)} separate tasks. Return exactly {len(parts)} items, one TASK per line, in this"
        " order:\n" + "\n".join(f"{n}. {part}" for n, part in enumerate(parts, 1))
    )


def _one_task_per_part(parsed: ParsedItems, parts: list[str]) -> None:
    """The last resort: one task per part in the user's words, the category the model chose for the whole."""
    base = parsed.items[0] if parsed.items else ParsedItem(type="TASK", title=parts[0])
    parsed.items = [
        ParsedItem(type="TASK", title=part[0].upper() + part[1:], category=base.category, tags=[])
        for part in parts
    ]


_PRIORITY_WORDS = (
    (re.compile(r"\b(?:hoch|hohe[nr]?|high|wichtig|dringend)\b", re.IGNORECASE), "HIGH"),
    (re.compile(r"\b(?:mittel|mittlere[nr]?|medium|normal)\b", re.IGNORECASE), "MEDIUM"),
    (re.compile(r"\b(?:niedrig|niedrige[nr]?|low|unwichtig)\b", re.IGNORECASE), "LOW"),
)
_NEW_TITLE = re.compile(
    r"(?:\bum\s+in|\bumbenennen\s+in|\bumbenannt\s+in|\bheißt\s+(?:jetzt|ab\s+jetzt)|\brename\w*\s+(?:it\s+)?to)"
    r"\s+[„\"']?(?P<title>[^\"“”'.!?]+?)[“\"']?\s*[.!?]?\s*$",
    re.IGNORECASE,
)
_DAY_WORD = re.compile(r"\b(?:" + "|".join(WEEKDAY_INDEX) + r"|übermorgen|morgen)\b", re.IGNORECASE)
# Words that name the kind of entry, not the entry ("Podcast-Idee").
_TYPE_WORDS = frozenset("idee aufgabe termin notiz ziel eintrag task idea note goal einkauf".split())


def _priority_from_text(text: str) -> str | None:
    """The one priority a sentence names, or None (none or several)."""
    found = {level for pattern, level in _PRIORITY_WORDS if pattern.search(text or "")}
    return found.pop() if len(found) == 1 else None


def _new_title_from_text(text: str) -> str | None:
    match = _NEW_TITLE.search(text or "")
    return match.group("title").strip() if match else None


def _day_from_text(text: str, target: datetime, now: datetime) -> str | None:
    """The one day a sentence moves an entry to, as YYYY-MM-DD, or None."""
    words = [word.casefold() for word in _DAY_WORD.findall(text or "")]
    if len(words) != 1:
        return None
    word = words[0]
    if word == "morgen":
        return (now + timedelta(days=1)).date().isoformat()
    if word == "übermorgen":
        return (now + timedelta(days=2)).date().isoformat()
    return _next_weekday(now, WEEKDAY_INDEX[word], target.strftime("%H:%M")).date().isoformat()


def _compound_part(term: str) -> str | None:
    """"Podcast-Idee" names the podcast: the one part left after the words
    for a kind of entry. Two real parts ("Steuer-Erklärung") give None."""
    parts = [part for part in re.split(r"[-–]", term) if len(part) >= 4 and part.casefold() not in _TYPE_WORDS]
    return parts[0] if len(parts) == 1 and "-" in term else None


_TO_WORD = re.compile(r"\b(?:auf|to|nach)\s+$", re.IGNORECASE)


def _target_time(text: str) -> str | None:
    """The one time a move is about: the only time in the sentence, or — when
    there are several ("von 9 Uhr auf 10 Uhr") — the only one after "auf",
    "to" or "nach". Anything else ("A auf 10 und B auf 11") is not one target
    and gives None (review 2026-11-23, live check)."""
    matches = list(_TIME.finditer(text or ""))
    if len(matches) > 1:
        matches = [m for m in matches if _TO_WORD.search(text[max(0, m.start() - 8):m.start()])]
    return _time_from_text(matches[0].group(0)) if len(matches) == 1 else None


_DONE_WORDS = re.compile(
    r"\b(?:gekauft|besorgt|geholt|erledigt|gemacht|bezahlt|abgeschickt|verschickt|bought|done|paid)\b", re.IGNORECASE
)


def _drop_created(summary: dict, entry: dict) -> None:
    """A twin this capture created and does not keep: gone from the database and
    from everything the answer says about it — the created bubbles and the
    "keine Kategorie" sentence (lived in, E64: the chat named a removed twin)."""
    items_service.delete_permanently(entry["id"])
    summary["created"].remove(entry)
    summary["uncategorised"] = [e for e in summary.get("uncategorised") or [] if e.get("id") != entry["id"]]


def _tick_off_twins(raw_text: str, summary: dict) -> None:
    """"Druckerpapier hab ich gekauft": the router took it for a new entry and a
    second "Druckerpapier" was created (corpus run E41). When the sentence says
    something is done and a created entry is the twin of exactly one open
    entry, that one is ticked off and the twin is not kept."""
    if not _DONE_WORDS.search(raw_text or ""):
        return
    created_ids = {entry["id"] for entry in summary["created"]}
    words = lambda text: {w.casefold() for w in re.findall(r"\w{4,}", text or "")}  # noqa: E731
    open_rows = [
        item for item in items_service.list_open_closable() if item.id not in created_ids
    ]
    for entry in list(summary["created"]):
        mine = words(entry["title"])
        if not mine or entry["type"] not in ("TASK", "SHOPPING_ITEM", "IDEA", "GOAL"):
            continue
        twins = [item for item in open_rows if words(item.title) == mine]
        if len(twins) != 1:
            continue
        twin = twins[0]
        _drop_created(summary, entry)
        summary["applied"].append({
            "item_id": twin.id, "action": "COMPLETE", "reason": t("chat.done_twin", title=twin.title),
            "before": {"done": twin.done, "done_at": twin.done_at.isoformat() if twin.done_at else None},
        })
        items_service.set_done(twin.id, True)


# A report of a state is short and is made of a participle or a state word —
# "Präsentation ist fertig", "Flug gebucht", "Herrn Weber hab ich erreicht".
# The participle is recognised by how German builds it, so no list has to know
# every verb (E53 showed that lists of words fail on the next sentence):
# ge…t / ge…en (with a separable prefix: abgeholt, angerufen), an inseparable
# prefix ending in -t (bezahlt, erreicht, verschickt), or -iert. Only words in
# lower case: nouns ("Gedanken") are capitalised. Named limit: a strong verb
# with an inseparable prefix ("unterschrieben", "verschoben") looks exactly like
# its infinitive ("verschieben") — an order — and is left out on purpose.
_PARTICIPLE = re.compile(
    r"(?<!\w)(?:"
    r"(?:ab|an|auf|aus|ein|mit|nach|vor|zu|zurück|weg|fest|um|los|hin|her|hoch|runter|durch|frei)?"
    r"ge[a-zäöüß]{2,}(?:t|en)"
    r"|(?:be|er|ver|zer|ent|emp|miss)[a-zäöüß]{3,}t"
    r"|[a-zäöüß]{3,}iert"
    r")(?!\w)"
)
# Words of that shape that are no participles: prepositions, adverbs and the
# infinitives of verbs that start with ge- themselves (an order, not a state).
_NOT_PARTICIPLES = frozenset({
    "gegen", "genug", "gestern", "gerade", "genau", "gelten", "gewinnen", "genießen", "gehören", "gestalten",
    "gebrauchen", "gelingen", "gefallen", "gewähren", "gewöhnen", "gestehen", "geschehen", "genehmigen",
    "gedenken", "geleiten", "gewährleisten",
})
_STATE_ENDINGS = frozenset({
    "fertig", "erledigt", "durch", "raus", "da", "weg", "vorbei", "drin", "geschafft", "geklärt", "bereit", "ok",
    "okay", "klar",
})
# Words of a report that name nothing.
_REPORT_FILLERS = frozenset({
    "habe", "haben", "hatte", "schon", "jetzt", "auch", "endlich", "heute", "gestern", "gerade", "noch", "dann",
    "alles", "wurde", "wurden", "sind", "inzwischen", "mittlerweile",
})
REPORT_MAX_WORDS = 6
# A report says that something IS done. These words say it is not, not yet,
# or should be — found by an outside attack on the rule ("Flug nie gebucht",
# "Paket wird abgeholt"); the filler filter alone let short ones through.
_NOT_A_REPORT = frozenset({
    "nie", "nicht", "kein", "keine", "keinen", "nix", "nichts", "noch", "wird", "werden", "muss", "müssen",
    "soll", "sollte", "sollen", "bitte", "lassen", "vergessen", "nochmal", "falls", "wenn", "ob",
})
# How a question opens when the "?" is left out.
_QUESTION_OPENERS = frozenset({
    "ob", "hab", "habe", "hast", "hat", "haben", "ist", "sind", "wurde", "wurden", "schon", "wann", "wo", "was",
    "wer", "wie", "welche", "welcher", "welches",
})


def _report_words(text: str) -> tuple[list[str], bool]:
    """The words that name something, and whether a state is reported at all.

    The state must be the sentence's last word: "Flug gebucht", "… hab ich
    erreicht", "… ist fertig". A form between nouns is a verb in the present
    ("Jonas bestellt Papier"), not a report.
    """
    words = re.findall(r"[\wäöüÄÖÜß-]+", text or "")
    if not words:
        return [], False
    last = words[-1]
    state = (_PARTICIPLE.fullmatch(last) is not None and last not in _NOT_PARTICIPLES) or (
        last.casefold() in _STATE_ENDINGS
    )
    named = [
        word.casefold() for word in words[:-1]
        if len(word) >= 4 and word.casefold() not in _REPORT_FILLERS
        and not (_PARTICIPLE.fullmatch(word) and word not in _NOT_PARTICIPLES)
    ]
    return named, state


def reports_a_state(text: str) -> bool:
    """A short sentence that says something is done: a participle or a state word."""
    said = (text or "").strip()
    if len(said.split()) > REPORT_MAX_WORDS or "?" in said:
        return False
    lowered = [word.casefold() for word in re.findall(r"[\wäöüÄÖÜß-]+", said)]
    if not lowered or lowered[0] in _QUESTION_OPENERS or _NOT_A_REPORT.intersection(lowered):
        return False
    named, state = _report_words(said)
    return state and bool(named)


def _names(word: str, title_word: str) -> bool:
    """Does a word of the sentence name this word of a title?

    The same word, or an inflection of it ("Pakete" / "Paket": one starts with
    the other, at most two letters apart), or the same first six letters
    ("Reifen" / "Reifenwechsel"), or the title word is a compound that ends
    with it ("Bericht" / "Quartalsbericht" — the head of a German compound is
    its last part). Five equal letters were too loose: "Rechner" named
    "Rechnungen" (outside attack, E56). Six equal letters count only where
    the rest is an ending ("bestellen" / "Bestellung") — "Steuerberater" and
    "Steuererklärung" share their first part and are two things (E83).
    """
    if word == title_word:
        return True
    short, long_ = sorted((word, title_word), key=len)
    if long_.startswith(short) and len(long_) - len(short) <= 2:
        return True
    if len(short) >= 6 and long_.startswith(short):
        return True  # the word is the first part: "Reifen" / "Reifenwechsel"
    shared = len(os.path.commonprefix([word, title_word]))
    if shared >= 6 and shared >= len(short) - 3:
        return True
    return len(word) >= 5 and title_word.endswith(word)


def _tick_off_reported(raw_text: str, summary: dict) -> None:
    """"Präsentation ist fertig" ticks off the one open entry it names (E56).

    Measured through the real pipeline: 0 of 8 such reports ticked anything
    off — five became a new entry, three vanished without a word. When the
    sentence reports a state and its other words all name exactly one open
    entry, that one is ticked off, and what this capture created under the
    same words is not kept. Two candidates are not guessed.
    """
    if summary["applied"] or not reports_a_state(raw_text):
        return
    named, _ = _report_words(raw_text)
    created_ids = {entry["id"] for entry in summary["created"]}
    words = lambda text: [w.casefold() for w in re.findall(r"[\wäöüÄÖÜß]{4,}", text or "")]  # noqa: E731
    candidates = [
        item for item in items_service.list_open_closable()
        if item.id not in created_ids and all(any(_names(w, t) for t in words(item.title)) for w in named)
    ]
    if len(candidates) != 1:
        return
    target = candidates[0]
    for entry in list(summary["created"]):
        if any(_names(w, t) for w in named for t in words(entry["title"])):
            _drop_created(summary, entry)
    summary["applied"].append({
        # Its own words: "es stand schon auf der Liste" belongs to the twin of a
        # purchase; a report of a state just ticks off (lived in, E64).
        "item_id": target.id, "action": "COMPLETE", "reason": t("chat.done_reported", title=target.title),
        "before": {"done": target.done, "done_at": target.done_at.isoformat() if target.done_at else None},
    })
    items_service.set_done(target.id, True)
    # A command the parse call tried and could not place was the misreading.
    summary["unresolved"] = []
    # Counts only: whether the rule fires in real use is the open question of E56.
    logging.getLogger(__name__).info("state report ticked off 1 entry (%d words)", len(raw_text.split()))


_POSTPONE_WORDS = re.compile(
    r"\b(?:erst|lieber|später|verschieb\w*|verschoben|postpone\w*|not until|rather)\b", re.IGNORECASE
)


# A postponement is short: "Rechnung Müller erst nächste Woche Montag".
POSTPONE_MAX_WORDS = 8
# Words of a postponement that say when, not what.
_WHEN_WORDS = frozenset({
    "erst", "lieber", "später", "nächste", "nächsten", "kommende", "kommenden", "diese", "dieser", "diesen",
    "woche", "wochen", "wochenende", "monat", "monats", "ende", "anfang", "mitte", "morgen", "übermorgen", "heute",
    "abend", "mittag", "vormittag", "nachmittag", "früh", "montag", "dienstag", "mittwoch", "donnerstag", "freitag",
    "samstag", "sonntag", "januar", "februar", "märz", "april", "juni", "juli", "august", "september", "oktober",
    "november", "dezember", "verschieben", "verschoben", "schieben", "machen", "dann", "noch",
})


def _postponed_names(raw_text: str) -> list[str]:
    """The words of a postponement that name the entry, not the new day.

    In German the nouns and names are capitalised: they name the entry, while
    the verb says what to do with it and may differ from the title's ("Herrn
    Weber erst morgen anrufen" for "Herrn Weber zurückrufen", lived in, E64).
    Typed all in lower case, every word is left to do the naming.
    """
    words = [
        word for word in re.findall(r"[\wäöüÄÖÜß]{4,}", raw_text or "")
        if word.casefold() not in _WHEN_WORDS and not any(ch.isdigit() for ch in word)
        and not word.casefold().startswith("verschieb")
    ]
    capitalised = [word for word in words if word[0].isupper()]
    return [word.casefold() for word in (capitalised or words)]


# What a postponement may come back as. An APPOINTMENT too: colibri wrote
# "Reifen wechseln lieber am Samstag" as an appointment on Saturday (E85).
_MOVABLE_AS = ("TASK", "IDEA", "GOAL", "NOTE", "APPOINTMENT")
_APPOINTMENT_WORD = re.compile(r"\b(?:termin\w*|appointment|meeting|besprechung)\b", re.IGNORECASE)


def _postponed_as_appointment(raw_text: str, made: Item) -> bool:
    """An appointment stands for a postponed entry only without a time of day
    and without the sentence calling it one: "Termin beim Steuerberater erst
    am Freitag um 10" is a meeting, not "Steuerberater anrufen" moved."""
    return made.due_at.strftime("%H:%M") == "00:00" and not _APPOINTMENT_WORD.search(raw_text or "")


class EmptyAnswer(RuntimeError):
    """The answer model returned nothing: the question failed, it was not answered."""


def _move_twins(raw_text: str, summary: dict) -> None:
    """"Rechnung Müller erst nächste Woche": the router took it for a new entry
    and a second, dated "Rechnung Müller" was created (E41, corpus E48 — a
    router example moved the wrong entry instead). When the sentence postpones
    and a created entry with a date names exactly one open entry (all of that
    entry's words, perhaps one more: "… bezahlen"), that one gets the date and
    the twin is not kept. A day without a time keeps the entry's time."""
    if not _POSTPONE_WORDS.search(raw_text or ""):
        return
    created_ids = {entry["id"] for entry in summary["created"]}
    words = lambda text: {w.casefold() for w in re.findall(r"\w{4,}", text or "")}  # noqa: E731
    open_rows = [item for item in items_service.list_open_closable() if item.id not in created_ids]
    for entry in list(summary["created"]):
        made = items_service.get(entry["id"])
        mine = words(entry["title"])
        # A NOTE too: after E55 the model sometimes writes a postponement down as
        # a dated note ("Bericht an Jonas kommt erst Donnerstag", corpus E48).
        if made is None or made.due_at is None or not mine or entry["type"] not in _MOVABLE_AS:
            continue
        if entry["type"] == "APPOINTMENT" and not _postponed_as_appointment(raw_text, made):
            continue
        twins = [
            item for item in open_rows
            if words(item.title) and words(item.title) <= mine and len(mine - words(item.title)) <= 1
        ]
        if len(twins) != 1:
            # The model may change the verb — "Rechnung Müller schreiben" came
            # back as "… bezahlen" (lived in, E64). Then the sentence itself
            # names the entry: its words without the time and the postponing
            # ones must all stand in exactly one open title.
            named = _postponed_names(raw_text)
            twins = [
                item for item in open_rows
                if named and all(any(_names(w, t) for t in words(item.title)) for w in named)
            ] if len(raw_text.split()) <= POSTPONE_MAX_WORDS else []
        if len(twins) != 1 or twins[0].due_at == made.due_at:
            continue
        twin = twins[0]
        due_at = made.due_at
        if due_at.strftime("%H:%M") == "00:00" and twin.due_at is not None:
            due_at = datetime.combine(due_at.date(), twin.due_at.time())
        before = twin.due_at.isoformat() if twin.due_at else None
        try:
            planner.update_item(twin.id, due_at=due_at)
        except planner.PlannerError:
            continue
        _drop_created(summary, entry)
        summary["applied"].append({
            "item_id": twin.id, "action": "SET_DUE", "reason": t("chat.moved_twin", title=twin.title),
            "before": {"due_at": before},
        })


def _keep_cue(raw_text: str, summary: dict) -> None:
    """"Wenn ich Herrn Kaya sehe, …": the cue becomes a visible tag on the
    closable entries the sentence created (services/cues.py)."""
    tokens = cues.parse_cue(raw_text)
    if not tokens:
        return
    tag = cues.tag_for(tokens)
    closable = [
        item for item in (items_service.get(entry["id"]) for entry in summary["created"])
        if item is not None and item.type.value in ("TASK", "IDEA", "GOAL", "SHOPPING_ITEM")
    ]
    # A reminder must come back with what to do: the small model titled "…,
    # nach dem Beamer fragen" as "Herrn Kaya nachfragen". With one entry, the
    # sentence's own action is its title (live check E42).
    action = cues.action_of(raw_text) if len(closable) == 1 else None
    for item in closable:
        fields = {"tags": [*item.tags, tag]} if tag not in item.tags else {}
        if action and item.title != action:
            fields["title"] = action
            for entry in summary["created"]:
                if entry["id"] == item.id:
                    entry["title"] = action
        if fields:
            items_service.update(item.id, **fields)


def _time_from_text(text: str) -> str | None:
    match = _TIME.search(text or "")
    if not match:
        return None
    raw_hour, raw_minute, part = match.groups()
    if raw_hour.isdigit():
        hour = int(raw_hour)
    else:
        hour = GERMAN_HOURS.get(raw_hour.casefold())
    if hour is None or not 0 <= hour <= 23:
        return None
    minute = int(raw_minute) if raw_minute else 0
    if not 0 <= minute <= 59:
        return None
    if part and part.casefold() in ("abends", "nachmittags") and hour < 12:
        hour += 12
    return f"{hour:02d}:{minute:02d}"


# A time span: "15-18 Uhr", "von 12 bis 14 Uhr", "12-00 uhr", "14:00-15:30". "Uhr" (or "h") is required unless both
# ends carry minutes — without it "04. - 08.10." is a range of days, not of hours.
_SPAN = re.compile(
    r"(?<![\d.])(\d{1,2})(?::(\d{2}))?\s*(?:-|–|bis)\s*(\d{1,2})(?::(\d{2}))?\s*(?:uhr|h)\b"
    r"|(?<![\d.])(\d{1,2}):(\d{2})\s*(?:-|–|bis)\s*(\d{1,2}):(\d{2})(?![\d.])",
    re.IGNORECASE,
)


def _spans(text: str) -> list[tuple[str, str]]:
    """Every time span of a text as ("HH:MM", "HH:MM"); "24" and "00" as the end are midnight."""
    found = []
    for match in _SPAN.finditer(text or ""):
        groups = match.groups()
        start_h, start_m, end_h, end_m = groups[:4] if groups[0] is not None else groups[4:]
        hours = int(start_h), int(end_h) % 24 if int(end_h) == 24 else int(end_h)
        minutes = int(start_m or 0), int(end_m or 0)
        if hours[0] <= 23 and hours[1] <= 23 and minutes[0] <= 59 and minutes[1] <= 59:
            found.append((f"{hours[0]:02d}:{minutes[0]:02d}", f"{hours[1]:02d}:{minutes[1]:02d}"))
    return found


def _keep_time_spans(raw_text: str, parsed: ParsedItems) -> None:
    """An appointment the model gave a start and no end gets the span's end from the words (E142).

    The model read "12-00 uhr" as a start alone, and "6-16 uhr" as 16:00 — the end taken for the start. A span
    belongs to the appointment that starts at its start. Only then, and only for the one appointment and the one
    span left, is a time at the span's end put right, or a missing time filled — "16 uhr meeting, 6-16 uhr support"
    must not move the meeting. An end the model gave stays.
    """
    spans = _spans(raw_text)
    open_items = [item for item in parsed.items if item.type == "APPOINTMENT" and item.due_date and not item.end_time]
    if not spans or not open_items:
        return
    for item in list(open_items):
        span = next((span for span in spans if span[0] == item.due_time), None)
        if span is not None:
            item.end_time = span[1]
            spans.remove(span)
            open_items.remove(item)
    taken = {item.due_time for item in parsed.items if item.due_time}
    if len(spans) == 1 and len(open_items) == 1:
        item, (start, end) = open_items[0], spans[0]
        if item.due_time is None or (item.due_time == end and start not in taken):
            item.due_time, item.end_time = start, end


# "Täglich um 8": an hour without "Uhr". Only read next to a series the user plainly wrote — elsewhere "um 8" can be
# "um 8 Prozent" or "um 8 Stück".
_BARE_HOUR = re.compile(r"\bum\s+(\d{1,2})(?::(\d{2}))?\b(?!\s*(?:%|prozent|percent|euro|€|stück|mal|minuten|cent))",
                        re.IGNORECASE)


def _bare_hour(text: str) -> str | None:
    match = _BARE_HOUR.search(text or "")
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    return f"{hour:02d}:{minute:02d}" if hour <= 23 and minute <= 59 else None


def _next_weekday(now: datetime, weekday: int, due_time: str | None) -> datetime:
    hour, minute = 0, 0
    if due_time:
        try:
            hour, minute = (int(part) for part in due_time.split(":", 1))
        except (ValueError, TypeError):
            hour = minute = 0
    days = (weekday - now.weekday()) % 7
    candidate = datetime.combine(now.date() + timedelta(days=days), time(hour, minute))
    if candidate <= now:
        candidate += timedelta(days=7)
    return candidate


def _ensure_recurrence(parsed: ParsedItems, raw_text: str, now: datetime) -> None:
    """Fill in a plainly written series the model missed.

    The prompt already asks for it, but a small model occasionally returns a
    one-off task for "jeden Montag ...". The user's wording is the stronger
    signal: one item, a recurrence phrase, and (for a "termin:") the type.
    """
    if len(parsed.items) != 1:
        return
    item = parsed.items[0]
    rule, weekday = _recurrence_from_text(raw_text)
    if rule is None:
        return
    item.recurrence = rule
    if raw_text.lstrip().casefold().startswith("termin"):
        item.type = "APPOINTMENT"
    if item.due_time is None:
        item.due_time = _time_from_text(raw_text) or _bare_hour(raw_text)
    if rule.startswith("daily:") and item.due_date is None and item.due_time is not None:
        # A daily series without a first day is on no day at all (E77): today if its hour is still ahead.
        hour, minute = (int(part) for part in item.due_time.split(":", 1))
        first = datetime.combine(now.date(), time(hour, minute))
        item.due_date = (first if first > now else first + timedelta(days=1)).date().isoformat()
    if weekday is not None and rule.startswith("weekly:"):
        due = _next_weekday(now, weekday, item.due_time)
        item.due_date = due.date().isoformat()
        if item.due_time is None:
            item.due_time = due.strftime("%H:%M")


class Pipeline:
    def __init__(
        self,
        client: LlmClient,
        on_token: Callable[[str], None] | None = None,
        on_found: Callable[[dict], None] | None = None,
    ):
        self.client = client
        # Where an Ask names the entries it reads from, before the model answers (task 1523).
        self.on_found = on_found
        # Where the visible answer is streamed to while it is being written.
        # Only the free-text generations use it; the schema-constrained calls in
        # between produce nothing a user would want to watch.
        self.on_token = on_token

    def process(
        self,
        raw_text: str,
        capture_id: int | None = None,
        now: datetime | None = None,
        context: list[Item] | None = None,
    ) -> dict:
        """Run the full capture pipeline; returns the chat summary dict.

        `context` are the entries attached to the message. A command is applied
        to one of them instead of being searched for by its words; new entries
        are recorded as without an attachment.
        """
        now = now or datetime.now()
        context = context or []
        summary: dict = {
            "created": [], "links_created": 0, "applied": [], "unresolved": [], "uncategorised": [],
        }
        log = logging.getLogger(__name__)
        parsed: ParsedItems | None = None
        if context:
            # Attached entries: "auf Freitag verschieben" is about them, and
            # only the router's prompt is shown them.
            route = self.client.structured(
                "router", prompts.load("router", with_language_rule=False),
                _user_message(raw_text, now) + _context_block(context), RouterResult, _router_model(),
            )
            log.info(
                "router decided new_items=%s commands=%s question=%s (model %s)",
                route.new_items, route.commands, route.question, _router_model(),
            )
        else:
            # No router: the parse call that every new entry needs anyway also
            # says whether the input changes existing entries or asks a
            # question (journal E55 — as accurate as the router on 78 labelled
            # sentences, and one model call fewer for every new entry).
            parsed = self._parse_items(raw_text, now)
            route = RouterResult(
                new_items=bool(parsed.items),
                commands=parsed.changes_existing,
                question=parsed.asks_question,
            )
            log.info(
                "parse decided items=%d changes_existing=%s asks_question=%s (model %s)",
                len(parsed.items), parsed.changes_existing, parsed.asks_question, _model(),
            )

        extracted = route.new_items or not (route.commands or route.question)
        if extracted:
            # Default to item extraction when nothing else matched — capturing
            # too much beats silently dropping input.
            if parsed is None:
                parsed = self._parse_items(raw_text, now)
            self._apply_items(parsed, capture_id, summary, now)
            _tick_off_twins(raw_text, summary)
            _move_twins(raw_text, summary)
            _keep_cue(raw_text, summary)
            self._maybe_research(raw_text, summary, now)
        if route.commands:
            parsed_commands = self.client.structured(
                "parse_commands", prompts.load("parse_commands"),
                _user_message(raw_text, now) + _context_block(context), ParsedCommands, _model(),
            )
            # Commands change EXISTING entries. Anything created by this very
            # capture is off limits: a mixed input made the model invent a
            # command against the note it had just dictated (measured), and
            # letting that through corrupts a brand-new entry.
            protected = {entry["id"] for entry in summary["created"]}
            missing_target = False
            for command in parsed_commands.commands:
                outcome = self._apply_command(command, summary, now, protected, context, raw_text)
                missing_target = missing_target or (
                    outcome == NO_TARGET and command.action not in RESCUE_EXEMPT_ACTIONS
                )
            if not extracted and not summary["applied"] and missing_target:
                # A command that schedules or renames something which does not
                # exist is usually a new entry the router misread: "termin:
                # heute 14:35, GUPPI testen" comes back as SET_DUE
                # against an entry that was never there (measured with the
                # small router model), and the capture would be dropped.
                # Recording it beats losing it — undo is one click away.
                # DELETE and COMPLETE are exempt: turning "weg damit" into a
                # brand-new entry is the one guess that is never right.
                # The second ask says that nothing matched: without a router it
                # is the parse call that misread, and the same words would get
                # the same answer (review of E55).
                self._apply_items(self._parse_items(raw_text, now, hint=NOTHING_MATCHED), capture_id, summary, now)
                if summary["created"]:
                    # It was a new entry after all; the failed command was the
                    # misreading, not something the user needs to see.
                    summary["unresolved"] = []
        _tick_off_reported(raw_text, summary)
        if route.question:
            # A question inside a capture still deserves an answer; the ASK
            # pipeline fetches its own data, so this is independent of the above.
            summary.update(self.process_ask(raw_text, now, context))
        # Entries waiting for a cue that this sentence names come back now
        # ("Wenn ich Herrn Kaya sehe, …" — services/cues.py).
        created_ids = {entry["id"] for entry in summary["created"]}
        said = " ".join([raw_text, *(entry["title"] for entry in summary["created"])])
        triggered = cues.triggered_by(said, exclude=created_ids)
        if triggered:
            summary["cues"] = triggered
        return summary

    # --- ask / review ------------------------------------------------------

    def _resolve_query(
        self, raw_text: str, now: datetime
    ) -> tuple[AskQuery, datetime | None, datetime | None]:
        query = self.client.structured(
            "ask_query", prompts.load("ask_query", with_language_rule=False),
            _user_message(raw_text, now), AskQuery, _model(),
        )
        start = end = None
        try:
            if query.period_start:
                start = datetime.strptime(query.period_start, "%Y-%m-%d")
            if query.period_end:
                end = datetime.strptime(query.period_end, "%Y-%m-%d").replace(hour=23, minute=59)
        except ValueError:
            start = end = None
        return query, start, end

    def process_ask(
        self, raw_text: str, now: datetime | None = None, context: list[Item] | None = None
    ) -> dict:
        """Question mode (§5): see guppi/ask.py."""
        from guppi.ask import AskPath  # here, not at the top: guppi.ask builds on this module

        return AskPath(self).process(raw_text, now, context)

    def process_review(self, raw_text: str, now: datetime | None = None) -> dict:
        """Review mode: markdown report over a period, from real period data."""
        now = now or datetime.now()
        _query, start, end = self._resolve_query(raw_text, now)
        if start is None:
            start = now - DEFAULT_REVIEW_SPAN
        if end is None:
            end = now
        user = (
            f"{prompts.current_date_line(now)}\nRequest: {raw_text}\n"
            f"Period: {prompts.format_date(start)} to {prompts.format_date(end)}\n\n"
            f"Completed in period:\n{agenda.format_items(agenda.done_between(start, end))}\n\n"
            f"Newly created in period:\n{agenda.format_items(agenda.created_between(start, end))}\n\n"
            f"Open/overdue tasks:\n{agenda.format_items(agenda.open_tasks(now))}"
        )
        # Rare, non-interactive, and the one output the user pastes into a
        # status report — the only generation worth the thinking latency.
        answer = self.client.generate(
            "review", prompts.load("review"), user, _quality_model(), think=True, on_token=self.on_token
        )
        if not (answer or "").strip():
            raise EmptyAnswer(f"the review model ({_quality_model()}) returned no text")
        return {"answer": answer}

    # --- meetings ----------------------------------------------------------

    def process_meeting(self, raw_text: str, now: datetime | None = None) -> dict:
        """Meeting mode: see guppi/meeting_page.py."""
        from guppi.meeting_page import MeetingPath  # here, not at the top: it builds on this module

        return MeetingPath(self).process(raw_text, now)

    # --- research (web) --------------------------------------------------

    def _maybe_research(self, raw_text: str, summary: dict, now: datetime) -> None:
        """Research on its own, when the message asks for facts the app lacks.

        The chat message is looked at: a question, or a word that points at
        prices, versions, laws or comparisons. The model then decides whether
        a research is really necessary — and what to search for. If it is, the
        result is written into the notes of the entry the capture produced, and
        the chat says so.

        Everything about this is optional: no model, no network or no search
        result means the capture stays exactly as it was. A capture must never
        be lost because the web was not reachable.
        """
        created = summary.get("created") or []
        if not created:
            return
        if (settings.get("auto_research") or "1") == "0":
            return
        if not research.may_need_research(raw_text):
            return
        try:
            need = self.client.structured(
                "research_need", prompts.load("research_need", with_language_rule=False),
                _user_message(raw_text, now), ResearchNeed, _model(),
            )
        except Exception:  # noqa: BLE001 — a capture must not fail over a check
            logging.getLogger(__name__).warning("research check failed", exc_info=True)
            return
        if not need.needed:
            return
        # Only the model's short query goes out, never the dictated sentence
        # itself: a dictation is private (privacy review 2026-11-23).
        search_query = (need.query or "").strip()
        if not search_query:
            logging.getLogger(__name__).info("research skipped: the model gave no search query")
            return
        try:
            results = research.search(search_query)
        except Exception:  # noqa: BLE001 — no web, no research, no problem
            logging.getLogger(__name__).warning("research search failed", exc_info=True)
            return
        if not results:
            return
        client = self._research_client() or self.client
        user = (
            f"{prompts.current_date_line(now)}\nQuestion: {raw_text}\n"
            f"Search query used: {search_query}\n\n"
            f"Search results:\n{research.format_results(results)}"
        )
        try:
            answer = client.generate(
                "research", prompts.load("research_answer"), user, _model()
            )
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("research answer failed", exc_info=True)
            return
        # The result belongs to the entry the capture produced — as a note,
        # not as a new entry of its own.
        item = items_service.get(created[0]["id"])
        if item is None:
            return
        note = research.as_note(answer, results)
        notes = "\n\n".join(part for part in (item.notes or "", note) if part.strip())
        items_service.update(item.id, notes=notes)
        summary["research"] = {
            "item_id": item.id,
            "title": item.title,
            "query": search_query,
            "answer": answer,
            "sources": [{"title": source.title, "url": source.url} for source in results],
        }

    def _research_client(self):
        """The explicitly chosen research model, or the normal local client.

        A cloud model is only used when the user picked one and a key exists.
        Everything else stays on the routed client, including the fallback when
        the cloud call fails.
        """
        from guppi.llm import openrouter

        chosen = (settings.get("research_model") or "").strip()
        return openrouter.client_for_model(chosen) if chosen else None

    def process_research(
        self, raw_text: str, now: datetime | None = None, context: list[Item] | None = None
    ) -> dict:
        """Recherche mode: derive a search query, hit the web, answer from results.

        This is the only pipeline that leaves the machine. The search query is
        model-generated but the answer is synthesized strictly from the fetched
        snippets, and every source is listed so the user can verify it."""
        now = now or datetime.now()
        # Attached entries are background for the query and the answer. They
        # leave the machine with the search request (and with a cloud model,
        # if one is set for research) — that is what attaching them here asks.
        background = _context_block(context or [])
        client = self._research_client() or self.client
        try:
            query = client.structured(
                "research_query", prompts.load("research_query", with_language_rule=False),
                _user_message(raw_text, now) + background, ResearchQuery, _model(),
            ).query.strip() or raw_text.strip()
        except Exception:  # noqa: BLE001 — a chosen cloud model must not lose RESEARCH
            if client is self.client:
                raise
            logging.getLogger(__name__).warning("research cloud query failed", exc_info=True)
            client = self.client
            query = client.structured(
                "research_query", prompts.load("research_query", with_language_rule=False),
                _user_message(raw_text, now) + background, ResearchQuery, _model(),
            ).query.strip() or raw_text.strip()

        results = research.search(query)
        if not results:
            return {"answer": t("research.none", query=query), "research_query": query, "sources": []}

        user = (
            f"{prompts.current_date_line(now)}\nQuestion: {raw_text}\n"
            f"{background}"
            f"Search query used: {query}\n\n"
            f"Search results:\n{research.format_results(results)}"
        )
        try:
            answer = client.generate(
                "research", prompts.load("research_answer"), user, _model(), on_token=self.on_token
            )
        except Exception:  # noqa: BLE001
            if client is self.client:
                raise
            logging.getLogger(__name__).warning("research cloud answer failed", exc_info=True)
            client = self.client
            answer = client.generate(
                "research", prompts.load("research_answer"), user, _model(), on_token=self.on_token
            )
        sources = "\n".join(f"- [{r.title}]({r.url})" for r in results)
        answer = f"{answer}\n\n**{t('research.sources')}:**\n{sources}"
        return {
            "answer": answer,
            "research_query": query,
            "sources": [{"title": r.title, "url": r.url} for r in results],
        }

    # --- items -----------------------------------------------------------

    def _parse_items(self, raw_text: str, now: datetime, hint: str = "") -> ParsedItems:
        """The new entries of an input, and what else it does (E55).

        `hint` is added to the user message — the rescue after a command that
        found nothing says so, because the same question gets the same answer.
        """
        system = prompts.load("parse_items")
        # The general categories go in, restricted by the schema; the tags in
        # use do not (see _user_message). The measurement that kept the list
        # out was about project names ("Zahnarzt" → "Stadtwerke"), an open set
        # the model latched onto — not about a closed list of general areas.
        user = _category_line() + _appointment_category_line() + _user_message(raw_text, now) + hint
        schema = parsed_items_schema(taxonomy.capture_categories())
        parsed = self.client.structured("parse_items", system, user, schema, _model())
        # What the input does besides new entries is decided here, once: the
        # repair rounds below are about dates and figures, and their answers
        # must not change it (review of E55).
        decided = (parsed.changes_existing, parsed.asks_question)

        implausible = [
            f"{item.title}: {item.due_date} {item.due_time or ''}"
            for item in parsed.items
            if not _resolve_due(item.due_date, item.due_time, now)[1]
        ]
        if implausible:
            # Semantic repair retry (§5): implausible resolved dates go back once.
            user += (
                "\nThese resolved dates are implausible (wrong year or too far away), "
                "please fix them: " + "; ".join(implausible)
            )
            parsed = self.client.structured("parse_items_repair_dates", system, user, schema, _model())

        # Before the numbers are counted: the digits of a restored URL are then
        # present and do not cost a repair round.
        _keep_urls(raw_text, parsed)
        # Also before the count: an end read from the words is a figure kept.
        _keep_time_spans(raw_text, parsed)
        # Only a purely new input can lose a figure: without a router the parse
        # call also sees commands and questions, and the 10 of "Zahnarzt auf
        # 10 Uhr" belongs to the command, not to an entry (journal E55). The
        # price, named: a mixed input gets no number repair.
        purely_new = parsed.items and not (parsed.changes_existing or parsed.asks_question)
        missing = lost_numbers(raw_text, _fields_of(parsed)) if purely_new else []
        if missing:
            # The other repair retry, for the other thing smoothing eats: the
            # numbers. One round only — a model that drops them twice will drop
            # them a third time, and a capture that is wrong beats no capture.
            user += (
                "\nThese numbers from the input are missing from your notes: "
                + ", ".join(missing)
                + ". Keep the notes as clean and as structured as you wrote them, but every"
                " figure of the input has to stand in them. Extract again, smoother, with"
                " all of these in it."
            )
            repaired = self.client.structured(
                "parse_items_repair_numbers", system, user, schema, _model()
            )
            _keep_urls(raw_text, repaired)
            _keep_time_spans(raw_text, repaired)
            still = lost_numbers(raw_text, _fields_of(repaired))
            # One line per round, with the model: whether the round is worth its
            # minutes is a question per model, and the log is where it is answered.
            log = logging.getLogger(__name__)
            if still:
                log.warning(
                    "number repair failed (model %s): %d of %d still missing — putting their words back",
                    _model(), len(still), len(missing),
                )
                unplaced = _keep_numbers(raw_text, repaired, still)
                if unplaced:
                    log.warning("could not put back %d figure(s): no entry or no words around them", len(unplaced))
            else:
                log.info("number repair succeeded (model %s): %d restored", _model(), len(missing))
            parsed = repaired
        # A model that invents a date usually invents the next day: the current
        # date line lists every upcoming weekday, and a shopping item or task
        # without one still comes back with tomorrow. No temporal wording in
        # the input means no due date in the result — except for a series,
        # whose rule is itself the schedule.
        if not _has_temporal_reference(raw_text):
            for item in parsed.items:
                if item.recurrence:
                    continue
                item.due_date = None
                item.due_time = None
        _ensure_recurrence(parsed, raw_text, now)
        _count_date(parsed, raw_text, now)
        _anchor_before(parsed, raw_text)
        _split_shopping(parsed)
        if shopping_from.from_recipe(raw_text):
            # After the figures were counted: an amount dropped on purpose is not a lost one (task 1849).
            for item in parsed.items:
                if item.type == ItemType.SHOPPING_ITEM.value:
                    item.title = shopping.article(item.title)
        parts = _listed_parts(raw_text)
        if parts and len(parsed.items) < len(parts):
            # One round with the parts numbered, as for dates and figures; then the parts themselves.
            listed = self.client.structured("parse_items_repair_list", system, user + _list_hint(parts), schema, _model())
            if len(listed.items) == len(parts):
                parsed.items = listed.items
            else:
                logging.getLogger(__name__).warning(
                    "list repair failed (model %s): %d items for %d parts — one task per part",
                    _model(), len(listed.items), len(parts),
                )
                _one_task_per_part(parsed, parts)
        parsed.changes_existing, parsed.asks_question = decided
        return parsed

    @staticmethod
    def _dedupe_series(items: list[ParsedItem]) -> list[ParsedItem]:
        """One entry per series, never one per occurrence (lesson learned #4).

        The prompt says so and 8B models still split a series into occurrences
        (measured: "jeden zweiten Dienstag Team-Retro" produced two entries), so
        the rule is enforced here too: same title + same rule = same series, and
        the earliest occurrence becomes the next due date.

        Returns the kept items.
        """
        kept: list[ParsedItem] = []
        by_series: dict[tuple[str, str], int] = {}
        for item in items:
            key = (item.title.strip().lower(), (item.recurrence or "").strip().lower())
            existing = by_series.get(key) if item.recurrence else None
            if existing is None:
                if item.recurrence:
                    by_series[key] = len(kept)
                kept.append(item)
                continue
            series = kept[existing]
            if (item.due_date or "") < (series.due_date or ""):
                series.due_date, series.due_time = item.due_date, item.due_time
        return kept

    def _apply_items(self, parsed: ParsedItems, capture_id: int | None, summary: dict, now: datetime) -> None:
        created: list[Item] = []
        known_tags = agenda.known_tags()
        parsed.items = self._dedupe_series(parsed.items)
        for parsed_item in parsed.items:
            due_at, plausible = _resolve_due(parsed_item.due_date, parsed_item.due_time, now)
            if not plausible:
                due_at = None  # repair retry already happened; drop rather than store nonsense
            end_at, all_day = _span(parsed_item, due_at)
            # At least one tag per entry, whatever the model said:
            # services/taxonomy.py fills in what it forgot, and reuses the
            # spellings already in use.
            tags = taxonomy.ensure_tags(parsed_item.title, parsed_item.tags, known=known_tags)
            categorised = parsed_item.type in taxonomy.CATEGORISED_TYPES
            if categorised:
                # A category from the list or none — never one made up here.
                category = taxonomy.resolve_category(parsed_item.category)
            elif parsed_item.type == ItemType.SHOPPING_ITEM.value:
                # The model can only name a general area, and "Haushalt &
                # Wohnen" is no shopping list: a capture goes on the default
                # list, and the editor moves it to another one.
                category = t("shopping.default_list")
            else:
                # Appointments have a list of their own: a name from it or
                # none — the general area the model may name is not theirs.
                category = taxonomy.resolve_category(parsed_item.category, taxonomy.APPOINTMENT)
            item = items_service.create(
                type=ItemType(parsed_item.type),
                title=parsed_item.title,
                notes=parsed_item.notes,
                category=category,
                tags=tags,
                due_at=due_at,
                end_at=end_at,
                all_day=all_day,
                priority=Priority(parsed_item.priority) if parsed_item.priority else None,
                recurrence=parsed_item.recurrence,
                source_capture_id=capture_id,
            )
            created.append(item)
            summary["created"].append(
                {
                    "id": item.id,
                    "type": item.type.value,
                    "title": item.title,
                    # When it was understood, so the chat can show it — the
                    # capture time alone read like a meeting's time. Desktop
                    # only: mail_sync.payload strips it from the wire.
                    "due_at": due_at.isoformat(timespec="minutes") if due_at else None,
                    # And until when — "04.10.–08.10. ganztägig" (E142). Desktop only as well.
                    "end_at": end_at.isoformat(timespec="minutes") if end_at else None,
                    "all_day": all_day,
                }
            )
            if categorised and category is None:
                # Said in the chat, so the user can file it — see ChatTurn.vue.
                summary.setdefault("uncategorised", []).append({"id": item.id, "title": item.title})

    # --- commands ----------------------------------------------------------

    def _search_candidates(self, terms: list[str], protected: set[int] | None = None) -> list[Item]:
        terms = [term for term in terms if term.strip()]
        if not terms:
            return []

        def clauses(term: str):
            pattern = entry_query.contains_pattern(term)
            return or_(
                Item.title.ilike(pattern, escape=entry_query.ESCAPE),
                Item.notes.ilike(pattern, escape=entry_query.ESCAPE),
                Item.category.ilike(pattern, escape=entry_query.ESCAPE),
                # tags is a JSON column; match against the serialized list
                cast(Item.tags, String).ilike(pattern, escape=entry_query.ESCAPE),
            )

        with session() as s:
            base = select(Item).where(Item.archived_at.is_(None))
            if protected:
                base = base.where(Item.id.not_in(protected))
            # Prefer entries matching ALL terms; fall back to ANY term.
            strict = list(s.scalars(base.where(*[clauses(t) for t in terms])).all())
            if strict:
                return strict
            return list(s.scalars(base.where(or_(*[clauses(t) for t in terms]))).all())

    def _resolve_target(
        self, command: ParsedCommand, terms: list[str], protected: set[int] | None = None
    ) -> Item | None:
        candidates = self._search_candidates(terms, protected)
        if not candidates:
            # "Podcast-Idee" is in no title; "Podcast" is (corpus run E41).
            parts = [part for part in (_compound_part(term) for term in terms) if part]
            if parts and len(parts) == len(terms):
                candidates = self._search_candidates(parts, protected)
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        return self._select_target(command, candidates)

    def _select_target(self, command: ParsedCommand, candidates: list[Item]) -> Item | None:
        """Let the model pick the entry a command means among several."""
        if len(candidates) > MAX_SELECTION_CANDIDATES:
            candidates = candidates[:MAX_SELECTION_CANDIDATES]
        lines = [
            f'id={item.id} type={item.type.value} title="{item.title}" '
            f"category={item.category or '-'} tags={','.join(item.tags) or '-'} "
            f"due={prompts.format_date(item.due_at) if item.due_at else '-'}"
            for item in candidates
        ]
        selection = self.client.structured(
            "select_target",
            prompts.load("select_target", with_language_rule=False),
            f"Command: {command.action} {command.model_dump_json(exclude_none=True)}\nCandidates:\n"
            + "\n".join(lines),
            Selection,
            _model(),
        )
        if selection.selected_id is None:
            return None
        return next((item for item in candidates if item.id == selection.selected_id), None)

    def _context_target(
        self, command: ParsedCommand, context: list[Item], protected: set[int] | None = None
    ) -> Item | None:
        """The attached entry a command is about. One attachment is the target
        whatever the command's words; among several the model picks, like
        between search candidates."""
        candidates = [item for item in context if item.id not in (protected or set())]
        if len(candidates) <= 1:
            return candidates[0] if candidates else None
        return self._select_target(command, candidates)

    def _apply_command(
        self,
        command: ParsedCommand,
        summary: dict,
        now: datetime,
        protected: set[int] | None = None,
        context: list[Item] | None = None,
        raw_text: str = "",
    ) -> str:
        """Apply one command. Returns APPLIED, NO_TARGET (nothing matched the
        search terms) or INVALID (matched, but the command itself was unusable)
        — process() needs the difference to decide whether the input was in
        truth a new entry. With attached entries the target is one of them,
        never an entry found by the command's words."""
        target = (
            self._context_target(command, context, protected)
            if context
            else self._resolve_target(command, command.search_terms, protected)
        )
        if target is None:
            summary["unresolved"].append(command.reason or " ".join(command.search_terms))
            return NO_TARGET

        # The small model names the command and drops its content, which the
        # sentence holds ("hohe Priorität", "um in Kickoff-Folien", "auf
        # Donnerstag"; corpus run E41). Read it from there — one value only.
        if command.action == "SET_PRIORITY" and not command.priority:
            command = command.model_copy(update={"priority": _priority_from_text(raw_text)})
        if command.action == "RENAME" and not command.new_title:
            command = command.model_copy(update={"new_title": _new_title_from_text(raw_text)})
        if (
            command.action == "SET_DUE" and not command.due_date and target.due_at is not None
            and _TIME.search(raw_text or "") is None
        ):
            day = _day_from_text(raw_text, target.due_at, now)
            if day:
                # A new day keeps the entry's time ("auf Donnerstag" moves the
                # 9:30 appointment to Thursday 9:30).
                keep = target.due_at.strftime("%H:%M")
                command = command.model_copy(update={"due_date": day, "due_time": None if keep == "00:00" else keep})

        applied = {"item_id": target.id, "action": command.action, "reason": command.reason}
        if command.action == "RENAME" and command.new_title:
            applied["before"] = {"title": target.title}
            items_service.update(target.id, title=command.new_title)
        elif command.action == "COMPLETE":
            applied["before"] = {"done": target.done, "done_at": target.done_at.isoformat() if target.done_at else None}
            items_service.set_done(target.id, True)
        elif command.action == "DELETE":
            applied["before"] = {"archived_at": None}
            items_service.archive(target.id)
        elif command.action == "SET_PRIORITY" and command.priority:
            applied["before"] = {"priority": target.priority.value if target.priority else None}
            items_service.update(target.id, priority=Priority(command.priority))
        elif command.action == "SET_DUE":
            due_date = command.due_date
            due_time = command.due_time
            if not due_date and not due_time:
                # The small model drops the time it writes into its own reason
                # ("auf 10:00 verschoben", due_time null — replayed with
                # qwen3.5:4b). The sentence holds it; read it from there.
                due_time = _target_time(raw_text)
            if not due_date and due_time and target.due_at is not None:
                # "Verschieb den Zahnarzt auf 10 Uhr" names a time, not a day:
                # the entry moves on the day it already has (found by using
                # the app — the command used to be dropped as invalid).
                due_date = target.due_at.date().isoformat()
            due_at, plausible = _resolve_due(due_date, due_time, now)
            if due_at is not None and due_at == target.due_at:
                # A "move" to where it already is changed nothing and must not
                # be reported as done.
                summary["unresolved"].append(command.reason or " ".join(command.search_terms))
                return INVALID
            # No date on a SET_DUE means the model failed to resolve one — report
            # it, never let it through as a null that would CLEAR the due date
            # (smaller models drop the date here; see BENCHMARK-quick.md).
            if due_at is None or not plausible:
                summary["unresolved"].append(command.reason or " ".join(command.search_terms))
                return INVALID
            applied["before"] = {"due_at": target.due_at.isoformat() if target.due_at else None}
            try:
                # Through the planner: a plan keeps its period, a step its bar.
                planner.update_item(target.id, due_at=due_at)
            except planner.PlannerError as error:
                logging.getLogger(__name__).info("SET_DUE refused by the planner: %s", error)
                summary["unresolved"].append(command.reason or " ".join(command.search_terms))
                return INVALID
        elif command.action == "SET_RECURRENCE" and command.recurrence:
            applied["before"] = {"recurrence": target.recurrence}
            items_service.update(target.id, recurrence=command.recurrence)
        else:
            summary["unresolved"].append(command.reason or command.action)
            return INVALID
        summary["applied"].append(applied)
        return APPLIED
