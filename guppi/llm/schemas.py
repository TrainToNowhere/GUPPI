"""Pydantic schemas for all structured LLM calls.

Deliberately small (DESKTOP_PLAN.md §5: one call, one task, smallest possible
schema). Dates are strings the model can produce reliably; combining and
validating them happens in code, never in the model.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator


class RouterResult(BaseModel):
    """Stage 1: what does the input contain?"""

    new_items: bool = Field(description="True if the input mentions new things to record")
    commands: bool = Field(description="True if the input asks to change existing entries")
    question: bool = Field(description="True if the input asks a question about existing data")


ITEM_TYPES = ("TASK", "IDEA", "GOAL", "APPOINTMENT", "SHOPPING_ITEM", "NOTE")
# Names a model writes for the app's types — German ones, and the obvious others.
_TYPE_NAMES = {
    "AUFGABE": "TASK", "TODO": "TASK", "TO-DO": "TASK",
    "IDEE": "IDEA",
    "ZIEL": "GOAL",
    "TERMIN": "APPOINTMENT", "EVENT": "APPOINTMENT", "MEETING_APPOINTMENT": "APPOINTMENT",
    "EINKAUF": "SHOPPING_ITEM", "SHOPPING": "SHOPPING_ITEM", "EINKAUFSLISTE": "SHOPPING_ITEM",
    "NOTIZ": "NOTE", "WIKI": "NOTE",
}


class ParsedItem(BaseModel):
    type: Literal["TASK", "IDEA", "GOAL", "APPOINTMENT", "SHOPPING_ITEM", "NOTE"]

    @field_validator("type", mode="before")
    @classmethod
    def _known_type(cls, value):
        """A type the model made up is read as the app's own. colibri wrote
        "REZEPT" for screen captures of recipes; the validation failed and the
        repair round sent the whole conversation again — twice the context,
        the size at which colibri moves to the CPU (E102). A name for one of
        the types is that type; any other kind of content is a note."""
        if not isinstance(value, str) or not value.strip():
            return value
        name = value.strip().upper().replace(" ", "_")
        if name in ITEM_TYPES:
            return name
        return _TYPE_NAMES.get(name, "NOTE")

    title: str
    notes: str | None = None
    category: str | None = Field(default=None, description="One of the listed categories, or null")
    tags: list[str] = Field(default_factory=list)
    due_date: str | None = Field(default=None, description="YYYY-MM-DD or null")
    due_time: str | None = Field(default=None, description="HH:MM or null")
    # An appointment over several days ("Urlaub 04. - 08.10.") or one whole day:
    # the last day itself, inclusive, and whether it has no time of day.
    end_date: str | None = Field(default=None, description="YYYY-MM-DD, last day of a range, or null")
    all_day: bool = Field(default=False, description="The appointment takes whole days, no time of day")
    # The end of a time span ("15-18 uhr"): every one the user captured lost it
    # (captures 46 51 56 67), one even became the start.
    end_time: str | None = Field(default=None, description="HH:MM, end of a time span, or null")
    priority: Literal["LOW", "MEDIUM", "HIGH"] | None = None
    recurrence: str | None = Field(
        default=None, description="e.g. daily:1, weekly:1, weekly:2, monthly_date, monthly_weekday"
    )


class ParsedItems(BaseModel):
    items: list[ParsedItem]
    # The parse call also says what else the input does, so a capture needs
    # no router call first (journal E55: as accurate as the router on 78
    # labelled sentences, one call fewer for every new entry).
    changes_existing: bool = Field(default=False, description="The input changes an entry that already exists")
    asks_question: bool = Field(default=False, description="The input asks about existing entries or the schedule")


def _category_field(categories: list[str]):
    """`category` restricted to the list, or null.

    The schema goes to the engine — as a grammar where it enforces one, else in
    the prompt (llm/colibri.py) — and pydantic checks the answer against it, so
    a category the model would make up never reaches the app.
    """
    return (
        Optional[Literal[tuple(categories)]],  # noqa: UP007 — Literal[...] | None needs a type, not a form
        Field(default=None, description="One of the listed categories, or null when none fits"),
    )


def plan_draft_result(candidate_ids: list[int]) -> type[BaseModel]:
    """The plan draft answer: `steps`, each pointing at one of `candidate_ids`.

    Same idea as `_category_field`: the id is a `Literal` the answer is
    checked against, and the model cannot name an entry that is not offered — it can
    only pick, never invent work. Built per call because the candidates change.
    """
    if not candidate_ids:
        raise ValueError("a draft needs at least one candidate")
    return _plan_draft_result(tuple(sorted(set(candidate_ids))))


@lru_cache(maxsize=8)
def _plan_draft_result(candidate_ids: tuple[int, ...]) -> type[BaseModel]:
    # One class per candidate set: the same set yields the same schema, so a
    # result can be checked against it.
    step = create_model(
        "PlanStep",
        item=(Literal[candidate_ids], Field(description="The id of the chosen candidate")),
        start_date=(str | None, Field(default=None, description="YYYY-MM-DD or null")),
        start_time=(str | None, Field(default=None, description="HH:MM or null")),
        # Required: as a grammar (Ollama then) an optional date was
        # left out for most steps (measured with gemma4:e4b) — a step without a
        # date has no bar in the chart. A date the code cannot read is still dropped.
        end_date=(str, Field(description="YYYY-MM-DD: the day the step ends or is due")),
        end_time=(str | None, Field(default=None, description="HH:MM or null")),
        minutes=(int | None, Field(default=None, description="Estimated minutes the step takes, or null")),
    )
    return create_model("PlanDraftResult", steps=(list[step], ...))


def parsed_items_schema(categories: list[str]) -> type[ParsedItems]:
    """ParsedItems whose `category` can only be one of `categories` or null.

    Built per call because the list belongs to the user and grows. Without a
    list there is nothing to restrict to, and the open schema stands.
    """
    return _parsed_items_schema(tuple(categories))


@lru_cache(maxsize=8)
def _parsed_items_schema(categories: tuple[str, ...]) -> type[ParsedItems]:
    # One class per list: the same list yields the same schema, so a call does
    # not build a model each time and a result can be checked against it.
    if not categories:
        return ParsedItems
    item = create_model("ParsedItem", __base__=ParsedItem, category=_category_field(list(categories)))
    return create_model("ParsedItems", __base__=ParsedItems, items=(list[item], ...))


class ParsedCommand(BaseModel):
    action: Literal[
        "RENAME", "COMPLETE", "DELETE", "SET_PRIORITY", "SET_DUE", "SET_RECURRENCE"
    ]
    search_terms: list[str] = Field(description="Words identifying the target entry")
    new_title: str | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH"] | None = None
    due_date: str | None = None
    due_time: str | None = None
    recurrence: str | None = None
    reason: str = Field(description="One short sentence confirming the change, for the chat")


class ParsedCommands(BaseModel):
    commands: list[ParsedCommand]


# Every field of the next two schemas has a default, so any object validates —
# a wrong-shaped answer ({"properties": {...}}, "keyword" for "keywords")
# passed as an empty one (E83: the Ask path lost its keywords in 24 of 40
# questions). Unknown keys fail instead, and the repair round asks again.
_NO_UNKNOWN_KEYS = ConfigDict(extra="forbid")


class AskQuery(BaseModel):
    """ASK/REVIEW stage 1: which data does the question need? The app fetches
    the data itself (lesson learned #2) — the model never guesses agenda content."""

    model_config = _NO_UNKNOWN_KEYS

    period_start: str | None = Field(default=None, description="YYYY-MM-DD or null")
    period_end: str | None = Field(default=None, description="YYYY-MM-DD or null")
    keywords: list[str] = Field(default_factory=list, description="The subject of the question and its usual variants (alternatives: any of them matches); empty for pure period questions")
    # A period can mean two different things, and answering one with the other
    # is how "what did I capture today" came back empty: the window was applied
    # to due dates, and what was captured this morning had no due date at all.
    about: Literal["due", "created"] = Field(
        default="due",
        description=(
            "'due' when the question is about when entries are due or what is "
            "scheduled, 'created' when it is about when they were added "
            "('what did I capture', 'what is new')"
        ),
    )
    # Structural filters, not search words: a question that names a category
    # wants the entries *of* it, not everything plus those. They restrict what
    # was fetched by period and keywords (see ask.AskPath._ask_data).
    categories: list[str] = Field(
        default_factory=list, description="Project areas the question asks for, empty otherwise"
    )
    tags: list[str] = Field(
        default_factory=list, description="Tags the question asks for (without '#'), empty otherwise"
    )


class ResearchQuery(BaseModel):
    """Recherche stage 1: turn the user's request into one web-search query."""

    query: str = Field(description="A concise web-search query (keywords, no full sentence)")


class ResearchNeed(BaseModel):
    """Does this message need a web research before it becomes an entry?

    Asked once per capture that produced an entry. The answer decides whether
    the app goes to the web on its own — and what it searches for.
    """

    needed: bool = Field(
        description="True only when answering needs facts the organizer cannot know"
    )
    query: str = Field(
        default="",
        description="The web-search query that would answer it, empty when no research is needed",
    )


class NoteSummary(BaseModel):
    """What a long note is about, in at most two sentences (services/summaries.py, task 1536)."""

    summary: str


class MeetingMeta(BaseModel):
    """Where a condensed meeting page belongs and what it covers.

    Asked after the page is written, from the page: the sections are its topics,
    and the category is the area the meeting belonged to. Its own call rather
    than a line in the page, because the page is what the user edits and reads —
    metadata squeezed into it is metadata that gets edited away.
    """

    model_config = _NO_UNKNOWN_KEYS

    category: str | None = Field(default=None, description="One of the listed categories, or null")
    tags: list[str] = Field(
        default_factory=list,
        description="3-6 short lowercase keywords, one per topic the page covers",
    )


def meeting_meta_schema(categories: list[str]) -> type[MeetingMeta]:
    """MeetingMeta whose `category` can only be one of `categories` or null."""
    return _meeting_meta_schema(tuple(categories))


@lru_cache(maxsize=8)
def _meeting_meta_schema(categories: tuple[str, ...]) -> type[MeetingMeta]:
    if not categories:
        return MeetingMeta
    return create_model("MeetingMeta", __base__=MeetingMeta, category=_category_field(list(categories)))


class Selection(BaseModel):
    """Stage 2 of target resolution: pick one candidate id (or none)."""

    selected_id: int | None
