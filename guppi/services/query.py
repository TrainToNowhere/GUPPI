"""The backend request behind a question — a small query language for the entries.

A question about the entries ("alle offenen Aufgaben zu GUPPI")
used to be answered from a period and a few keywords, and what the app did
with it was invisible. This module makes the request itself a thing: it is
written down, it can be run, and it returns the entries it names.

The language is deliberately tiny and readable:

    where title contains GUPPI and type = NOTE and status = open

* fields: text, title, notes, category, tags, type, status, priority, due, created
* operators: contains, =, !=, <, <=, >, >=
* values: a word, or a text in quotes; ``contains`` takes alternatives
  separated by ``|`` (``text contains KI | "künstliche Intelligenz"``)

``text`` is the topic of an entry: its title, notes, category and tags at once.
A question about a subject is answered by any of them — a task filed under the
category "MindUnload" is about MindUnload even when its title does not say so.
A search word of up to three letters ("KI") has to stand as a word of its own;
as a part of a word it would find every "Kinder" and "Kickoff".

Every clause can be parsed back (`parse`), so the app can show the request it
ran and run it again — the query in the chat is not a picture of the work, it
*is* the work.

Two things make it useful rather than decorative:

* it runs against the database, not against a model — the result is exact, and
  it is the same answer whether Ollama is switched on or off;
* it is built from the question, so asking the same question twice asks the
  database the same thing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time

from sqlalchemy import String, cast, or_, select

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority

# --- the vocabulary ---------------------------------------------------------

TEXT_FIELDS = ("text", "title", "notes", "category", "tags")
TYPE_VALUES = tuple(kind.value for kind in ItemType)
STATUS_VALUES = ("open", "done", "archived")
PRIORITY_VALUES = ("LOW", "MEDIUM", "HIGH", "NONE")
DATE_FIELDS = ("due", "created", "done")

# The longer operators come first: "<=" has to be read before "<".
OPERATORS = ("contains", "!=", "<=", ">=", "=", "<", ">")

FIELDS = TEXT_FIELDS + ("type", "status", "priority") + DATE_FIELDS

# The order the conditions are written in. It is the order a person reads them
# in: what it says, then what it is, then where it stands.
FIELD_ORDER = {
    "text": -1, "title": 0, "notes": 1, "category": 2, "tags": 3,
    "type": 4, "status": 5, "priority": 6,
    "due": 7, "created": 8, "done": 9,
}

# The noun in the question names the type of the entries asked for.
TYPE_NOUNS = (
    (r"\b(?:aufgaben?|tasks?)\b", ItemType.TASK),
    (r"\b(?:ideen?|ideas?)\b", ItemType.IDEA),
    (r"\b(?:ziele|ziel|goals?)\b", ItemType.GOAL),
    (r"\b(?:notizen?|notes?|wiki)\b", ItemType.NOTE),
    (r"\b(?:termine?|term|appointments?|meetings?)\b", ItemType.APPOINTMENT),
    (r"\b(?:eink(?:au|ö)fe|einkaufs?liste|shopping)\b", ItemType.SHOPPING_ITEM),
)

STATUS_WORDS = (
    (r"\b(?:archiviert(?:e|en)?|archivierte|archive)\b", "archived"),
    (r"\b(?:erledigt(?:e|en)?|abgehakt|geschlossene?n?|done|closed)\b", "done"),
    (r"\b(?:offen(?:e|en)?|un(?:erledigt|fertig)|offene?n?|open)\b", "open"),
    # "Was steht diese Woche an?" asks for what is still to come — not for
    # what was ticked off a minute ago (found by using the app, 2026-11-23).
    # Only as the closing phrase ("Was steht diese Woche an?"), not any later
    # "an" ("… über den Anruf an Frau Berger?"; review 2026-11-23).
    (r"\bsteh(?:t|en)\b(?:\s+\S+){0,4}?\s+an\s*[?.!]?\s*$|\banstehende?[nrs]?\b|\bcoming\s+up\b|\bupcoming\b",
     "open"),
)

# A topic after a preposition: "offene Aufgaben zu GUPPI".
_TOPIC = re.compile(
    r"\b(?:zu|zur|zum|bezüglich|bezueglich|wegen|über|ueber|about|regarding)\s+"
    r"(?:dem\s+|der\s+|das\s+|the\s+)?(?P<topic>[^,.;?!]+)",
    re.IGNORECASE,
)
# Words that never are the topic itself.
_TOPIC_NOISE = {
    "sachen", "them", "allen", "allem", "mir", "bitte",
    "dem projekt", "dem thema", "thema", "topic", "allen themen",
}
# Words that introduce the subject without being part of it: "zum Thema X".
_TOPIC_LEAD = {"thema", "themen", "projekt", "topic", "project", "bereich", "stichwort", "the"}
# The subject ends where the sentence continues: "… zu GUPPI einen
# prompt für …" is about GUPPI, not about the rest of the line.
_TOPIC_STOP = {
    "erstelle", "erstelle einen", "erstelle aus", "aus", "prompt", "prompts",
    "frage", "fragen", "was", "wie", "welche", "welchen", "welcher", "gib",
    "zeig", "zeige", "liste", "nenne", "mach", "mache", "erstelle eine",
    "für", "fuer", "zur", "und", "oder", "mit", "über", "ueber", "damit",
    "daraus", "als", "bitte", "eine", "einen", "einem", "einer", "das", "der",
    "die", "dem", "den", "des",
    # The verbs a question goes on with: "… zu KI abgespeichert?", "… zu X gibt es".
    "gibt", "gibts", "gab", "habe", "hab", "hast", "hat", "haben", "ist", "sind", "war", "steht",
    "stehen", "liegt", "liegen", "gespeichert", "abgespeichert", "gespeichert?", "notiert",
    "aufgeschrieben", "angelegt", "erfasst", "vorhanden", "offen", "noch", "schon", "denn", "alles",
    "etwas", "was", "is", "are", "do", "does", "have", "has", "saved", "stored",
}
# A subject longer than this is a sentence, not a subject.
_TOPIC_MAX_WORDS = 5


class QueryError(ValueError):
    """The request cannot be read — a field, an operator or a value is wrong."""


@dataclass(frozen=True)
class Condition:
    field: str
    op: str
    value: str

    def clause(self) -> str:
        return f"{self.field} {self.op} {self.value}"


@dataclass(frozen=True)
class Query:
    conditions: tuple[Condition, ...] = ()

    def clause(self) -> str:
        """The request as one line: ``where title contains X and type = NOTE``."""
        if not self.conditions:
            return ""
        return "where " + " and ".join(
            condition.clause() for condition in self.sorted_conditions()
        )

    def sorted_conditions(self) -> list[Condition]:
        return sorted(
            self.conditions,
            key=lambda condition: (FIELD_ORDER.get(condition.field, 99), condition.field),
        )

    def with_field(self, field: str, op: str, value: str) -> "Query":
        """The same request with one more condition (or the same one again)."""
        conditions = [
            condition
            for condition in self.conditions
            if not (condition.field == field and condition.op == op)
        ]
        conditions.append(Condition(field, op, value))
        return Query(tuple(conditions))

    def without_field(self, field: str) -> "Query":
        return Query(tuple(c for c in self.conditions if c.field != field))

    def fields(self) -> set[str]:
        return {condition.field for condition in self.conditions}


# --- parsing ---------------------------------------------------------------

_TOKEN = re.compile(
    r"""\s*(?:
        (?P<quoted>"[^"]*"|'[^']*')
      | (?P<word>[^\s]+
        (?:\s+(?!(?:and|AND|And)\b)[^\s]+)*
      )
    )""",
    re.VERBOSE,
)

_SPLIT = re.compile(r"\s+(and|AND|And)\s+")
_WHERE = re.compile(r"^\s*where\b\s*", re.IGNORECASE)


def _tokenize(text: str) -> list[str]:
    """The parts of a request: quoted texts stay one part."""
    parts: list[str] = []
    position = 0
    while position < len(text):
        match = _TOKEN.match(text, position)
        if match is None:
            break
        position = match.end()
        if match.group("quoted"):
            parts.append(match.group("quoted"))
        elif match.group("word"):
            parts.append(match.group("word"))
    return parts


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse(text: str) -> Query:
    """Read a request. Raises QueryError when it cannot be read."""
    raw = (text or "").strip()
    if not raw:
        raise QueryError("empty request")
    body = _WHERE.sub("", raw)
    if body == raw and not raw.lower().startswith("where"):
        # A request without the keyword is still a request: "title = X".
        body = raw
    chunks = _SPLIT.split(body)
    conditions: list[Condition] = []
    for index in range(0, len(chunks), 2):
        part = chunks[index].strip()
        if not part:
            continue
        conditions.append(_parse_condition(part))
    if not conditions:
        raise QueryError("the request has no condition")
    return Query(tuple(conditions))


def _parse_condition(part: str) -> Condition:
    tokens = part.split(None, 1)
    if len(tokens) != 2:
        raise QueryError(f"cannot read the condition: {part!r}")
    field, rest = tokens[0].strip().lower(), tokens[1].strip()
    if field not in FIELDS:
        raise QueryError(f"unknown field: {field}")
    operator = None
    value = rest
    for candidate in OPERATORS:
        if rest.startswith(candidate) and (
            len(rest) == len(candidate) or not rest[len(candidate)].isalnum()
        ):
            operator = candidate
            value = rest[len(candidate) :].strip()
            break
    if operator is None:
        # A text field without an operator means "contains" — that is what
        # "title GUPPI" says.
        if field not in TEXT_FIELDS:
            raise QueryError(f"unknown operator in: {part!r}")
        operator = "contains"
    if operator == "contains" and field not in TEXT_FIELDS:
        raise QueryError(f"unknown operator in: {part!r}")
    value = value.strip()
    # Alternatives keep their own quotes: "a b" | "c d" is two texts, not one.
    if "|" not in value:
        value = _unquote(value)
    elif operator != "contains":
        raise QueryError(f"alternatives need contains: {part!r}")
    if not value or ("|" in value and not alternatives(value)):
        raise QueryError(f"the condition has no value: {part!r}")
    if field == "type" and value.upper() not in TYPE_VALUES:
        raise QueryError(f"unknown type: {value}")
    if field == "status" and value.lower() not in STATUS_VALUES:
        raise QueryError(f"unknown status: {value}")
    if field == "priority" and value.upper() not in PRIORITY_VALUES:
        raise QueryError(f"unknown priority: {value}")
    return Condition(field, operator, value)


# --- running ---------------------------------------------------------------

def alternatives(value: str) -> list[str]:
    """The search words of one condition: ``KI | "künstliche Intelligenz"``."""
    return [_unquote(part.strip()) for part in value.split("|") if _unquote(part.strip())]


def _quote(word: str) -> str:
    return f'"{word}"' if re.search(r"\s|\|", word) else word


ESCAPE = "\\"


def _like(value: str) -> str:
    """The text with LIKE's wildcards and the escape character made literal."""
    return value.replace(ESCAPE, ESCAPE * 2).replace("%", ESCAPE + "%").replace("_", ESCAPE + "_")


def contains_pattern(value: str) -> str:
    """A LIKE pattern for "contains this text", literally — use with escape=ESCAPE.
    The one rule for every LIKE search in the app (agenda.search, the command search)."""
    return f"%{_like(value)}%"


def _any_text_clause(value: str):
    """Any of the alternatives, in any of the text fields."""
    clauses = []
    for word in alternatives(value):
        pattern = f"%{_like(word)}%"
        clauses.extend((
            Item.title.ilike(pattern, escape=ESCAPE),
            Item.notes.ilike(pattern, escape=ESCAPE),
            Item.category.ilike(pattern, escape=ESCAPE),
            cast(Item.tags, String).ilike(pattern, escape=ESCAPE),
        ))
    return or_(*clauses)


def _text_clause(field: str, op: str, value: str):
    if op == "contains" and (field == "text" or "|" in value):
        if field == "text":
            return _any_text_clause(value)
        return or_(*(_text_clause(field, op, word) for word in alternatives(value)))
    pattern = f"%{_like(value)}%"
    if field == "text":
        return _any_text_clause(value)
    if field == "title":
        return Item.title.ilike(pattern, escape=ESCAPE)
    if field == "notes":
        return Item.notes.ilike(pattern, escape=ESCAPE)
    if field == "category":
        # "=" is the whole name (case-insensitive), "contains" a part of it.
        return Item.category.ilike(pattern if op == "contains" else _like(value), escape=ESCAPE)
    # tags live in a JSON column
    return cast(Item.tags, String).ilike(
        pattern if op == "contains" else f'%"{_like(value)}"%', escape=ESCAPE
    )


def _status_clause(status: str) -> tuple:
    status = status.lower()
    if status == "archived":
        return (Item.archived_at.is_not(None),)
    if status == "done":
        return (Item.archived_at.is_(None), Item.done.is_(True))
    return (Item.archived_at.is_(None), Item.done.is_(False))


def _date_clause(field: str, op: str, value: str):
    column = {"due": Item.due_at, "created": Item.created_at, "done": Item.done_at}[field]
    try:
        moment = datetime.combine(datetime.strptime(value, "%Y-%m-%d").date(), time(0, 0))
    except ValueError as error:
        raise QueryError(f"not a date: {value}") from error
    end_of_day = moment.replace(hour=23, minute=59, second=59)
    if op == "=":
        return (column >= moment, column <= end_of_day)
    if op == "<":
        return (column < moment,)
    if op == "<=":
        return (column <= end_of_day,)
    if op == ">":
        return (column > end_of_day,)
    if op == ">=":
        return (column >= moment,)
    raise QueryError(f"unknown operator for a date: {op}")


def _where(query: Query):
    clauses = []
    for condition in query.conditions:
        field, op, value = condition.field, condition.op, condition.value
        if field == "type":
            clauses.append(Item.type == ItemType(value.upper()))
        elif field == "status":
            clauses.extend(_status_clause(value))
        elif field == "priority":
            if value.upper() == "NONE":
                clauses.append(Item.priority.is_(None))
            else:
                clauses.append(Item.priority == Priority(value.upper()))
        elif field in DATE_FIELDS:
            clauses.extend(_date_clause(field, op, value))
        else:
            if op in ("=", "!="):
                clause = _text_clause(field, "=", value)
                clauses.append(clause if op == "=" else ~clause)
            elif op == "contains":
                clauses.append(_text_clause(field, "contains", value))
            else:
                raise QueryError(f"unknown operator for a text field: {op}")
    return clauses


def run(query: Query | str) -> list[Item]:
    """Run a request and return the entries it names.

    A request that cannot be read returns nothing rather than everything: a
    broken filter must never look like an answer.
    """
    if isinstance(query, str):
        try:
            query = parse(query)
        except QueryError:
            return []
    with session() as s:
        rows = list(
            s.scalars(
                select(Item)
                .where(*_where(query))
                .order_by(Item.archived_at.is_not(None), Item.done, Item.due_at.is_(None), Item.due_at, Item.created_at.desc())
            ).all()
        )
    return [item for item in rows if _exact_tags_hold(item, query) and _short_words_hold(item, query)]


# A word this short is a word of its own, never a part of one: "KI" is not
# "Kinder", "AI" is not "Mail".
SHORT_WORD = 3


def word_pattern(word: str) -> re.Pattern:
    """The search word as a pattern: a short one as a whole word, a longer one
    anywhere (German compounds: "Webentwicklung" answers to "entwicklung")."""
    escaped = re.escape(word.strip())
    if len(word.strip()) <= SHORT_WORD:
        return re.compile(rf"(?<![^\W_]){escaped}(?![^\W_])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def _field_texts(item: Item, field: str) -> list[str]:
    tags = " ".join(item.tags or [])
    return {
        "text": [item.title, item.notes or "", item.category or "", tags],
        "title": [item.title],
        "notes": [item.notes or ""],
        "category": [item.category or ""],
        "tags": [tags],
    }[field]


def _short_words_hold(item: Item, query: Query) -> bool:
    """SQL can only look for a part of a word; a short search word is checked
    again here, as a whole word."""
    for condition in query.conditions:
        if condition.field not in TEXT_FIELDS or condition.op != "contains":
            continue
        words = alternatives(condition.value)
        if not any(len(word) <= SHORT_WORD for word in words):
            continue
        texts = _field_texts(item, condition.field)
        if not any(word_pattern(word).search(text) for word in words for text in texts):
            return False
    return True


def _exact_tags_hold(item: Item, query: Query) -> bool:
    """``tags = x`` is an exact tag, not a substring of the JSON list."""
    for condition in query.conditions:
        if condition.field != "tags" or condition.op not in ("=", "!="):
            continue
        has = condition.value.casefold() in {tag.casefold() for tag in (item.tags or [])}
        if condition.op == "=" and not has:
            return False
        if condition.op == "!=" and has:
            return False
    return True


def count(query: Query | str) -> int:
    return len(run(query))


# --- building a request from a question -----------------------------------

def type_from_text(text: str) -> ItemType | None:
    """The type the question asks for — "offene Aufgaben" means tasks."""
    lowered = (text or "").casefold()
    for pattern, kind in TYPE_NOUNS:
        if re.search(pattern, lowered):
            return kind
    return None


def status_from_text(text: str) -> str | None:
    """The state the question asks for — "offene", "erledigte", "archivierte"."""
    lowered = (text or "").casefold()
    for pattern, status in STATUS_WORDS:
        if re.search(pattern, lowered):
            return status
    return None


def topic_from_text(text: str) -> str:
    """The subject the question is narrowed to — "… zu GUPPI"."""
    match = _TOPIC.search(text or "")
    if match is None:
        return ""
    words = match.group("topic").split()
    while words and words[0].casefold().strip(".,;:!?") in _TOPIC_LEAD:
        words.pop(0)
    subject: list[str] = []
    for word in words:
        if word.casefold().strip(".,;:!?") in _TOPIC_STOP:
            break
        subject.append(word)
        if len(subject) >= _TOPIC_MAX_WORDS:
            break
    topic = " ".join(subject).strip(" .?!,;:")
    if not topic or topic.casefold() in _TOPIC_NOISE:
        return ""
    return topic


def build(
    text: str,
    *,
    keywords: list[str] | None = None,
    categories: list[str] | None = None,
    tags: list[str] | None = None,
    period_start: str | None = None,
    period_end: str | None = None,
    about: str = "due",
) -> Query:
    """The request a question asks for.

    Everything that can be read without a model is read from the question
    itself (the type, the state, the subject); the rest comes from the
    resolved query (keywords, categories, tags, the period).
    """
    conditions: list[Condition] = []

    keywords = [keyword for keyword in (keywords or []) if (keyword or "").strip()]
    if not keywords:
        # Without a model the subject of the question is still readable.
        topic = topic_from_text(text)
        if topic:
            keywords = [topic]
    # The search words are alternatives, not a chain: "KI" and "künstliche
    # Intelligenz" name the same subject, and asking for both at once finds the
    # entries that happen to say it twice. A word that only names the kind of
    # entry ("Aufgaben", "Wiki") or its state ("offen") is not a topic — the
    # type and the state are read from the question below.
    words: list[str] = []
    for keyword in keywords:
        needle = (keyword or "").strip()
        if not needle or _is_kind_or_state(needle):
            continue
        if needle.startswith("#"):
            conditions.append(Condition("tags", "=", needle.lstrip("#")))
        elif needle.casefold() not in {word.casefold() for word in words}:
            words.append(needle)
    if words:
        conditions.append(Condition("text", "contains", " | ".join(_quote(word) for word in words)))

    for category in categories or []:
        name = (category or "").strip()
        if name:
            conditions.append(Condition("category", "=", name))

    for tag in tags or []:
        name = (tag or "").strip().lstrip("#")
        if name:
            conditions.append(Condition("tags", "=", name))

    if period_start:
        conditions.append(Condition("created" if about == "created" else "due", ">=", period_start))
    if period_end:
        conditions.append(Condition("created" if about == "created" else "due", "<=", period_end))

    kind = type_from_text(text)
    if kind is not None:
        conditions.append(Condition("type", "=", kind.value))

    status = status_from_text(text)
    if status is not None:
        conditions.append(Condition("status", "=", status))

    return Query(tuple(conditions))


def _is_kind_or_state(word: str) -> bool:
    lowered = word.casefold()
    return any(
        re.fullmatch(pattern, lowered)
        for pattern, _ in (*TYPE_NOUNS, *STATUS_WORDS)
    )


def resolve(text: str, query: Query) -> tuple[Query, list[Item]]:
    """The request that is actually run — and what it returned.

    A request that names a type the entries do not have is not the end of the
    story: the type is dropped, and if the remaining request names exactly one
    type, that type goes back into the request. The request the user sees is
    therefore always the one that returned the entries — and it returns them.
    """
    candidates = [query]
    if "type" in query.fields():
        candidates.append(query.without_field("type"))
    for candidate in candidates:
        rows = run(candidate)
        if not rows:
            continue
        if "type" in candidate.fields():
            return candidate, rows
        kinds = {item.type for item in rows}
        if len(kinds) == 1:
            kind = next(iter(kinds))
            candidate = candidate.with_field("type", "=", kind.value)
        return candidate, rows
    return query, []


def holds_kind_and_state(item: Item, query: Query) -> bool:
    """Does an entry have the type and the state the request names?

    The data a question is answered from comes from more than one search; this
    keeps the ones that contradict the question itself ("offene Aufgaben" gets
    no ticked-off task and no note) out of the answer.
    """
    for condition in query.conditions:
        if condition.field == "type" and item.type != ItemType(condition.value.upper()):
            return False
        if condition.field == "status":
            status = condition.value.lower()
            if status == "archived" and item.archived_at is None:
                return False
            if status == "done" and (item.archived_at is not None or not item.done):
                return False
            if status == "open" and (item.archived_at is not None or item.done):
                return False
    return True


def describe(query: Query | str) -> str:
    """The request as one line — what the chat shows."""
    if isinstance(query, str):
        try:
            query = parse(query)
        except QueryError:
            return query
    return query.clause()
