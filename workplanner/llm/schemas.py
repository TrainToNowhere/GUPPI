"""Pydantic schemas for all structured LLM calls.

Deliberately small (DESKTOP_PLAN.md §5: one call, one task, smallest possible
schema). Dates are strings the model can produce reliably; combining and
validating them happens in code, never in the model.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class RouterResult(BaseModel):
    """Stage 1: what does the input contain?"""

    new_items: bool = Field(description="True if the input mentions new things to record")
    commands: bool = Field(description="True if the input asks to change existing entries")
    question: bool = Field(description="True if the input asks a question about existing data")


class ParsedItem(BaseModel):
    type: Literal["TASK", "IDEA", "GOAL", "APPOINTMENT", "NOTE"]
    title: str
    notes: str | None = None
    category: str | None = Field(default=None, description="Project or topic area")
    tags: list[str] = Field(default_factory=list)
    due_date: str | None = Field(default=None, description="YYYY-MM-DD or null")
    due_time: str | None = Field(default=None, description="HH:MM or null")
    priority: Literal["LOW", "MEDIUM", "HIGH"] | None = None
    recurrence: str | None = Field(
        default=None, description="e.g. daily:1, weekly:1, weekly:2, monthly_date, monthly_weekday"
    )


class ParsedLink(BaseModel):
    """Link between two items of the same parse result, by list index."""

    a_index: int
    b_index: int
    relation: Literal["RELATED", "SAME_TOPIC", "DEPENDS_ON", "PART_OF"] = "RELATED"


class ParsedItems(BaseModel):
    items: list[ParsedItem]
    links: list[ParsedLink] = Field(default_factory=list)


class ParsedCommand(BaseModel):
    action: Literal[
        "RENAME", "COMPLETE", "DELETE", "SET_PRIORITY", "SET_DUE", "SET_RECURRENCE", "LINK"
    ]
    search_terms: list[str] = Field(description="Words identifying the target entry")
    new_title: str | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH"] | None = None
    due_date: str | None = None
    due_time: str | None = None
    recurrence: str | None = None
    link_search_terms: list[str] = Field(
        default_factory=list, description="For LINK: words identifying the second entry"
    )
    reason: str = Field(description="One short sentence confirming the change, for the chat")


class ParsedCommands(BaseModel):
    commands: list[ParsedCommand]


class AskQuery(BaseModel):
    """ASK/REVIEW stage 1: which data does the question need? The app fetches
    the data itself (lesson learned #2) — the model never guesses agenda content."""

    period_start: str | None = Field(default=None, description="YYYY-MM-DD or null")
    period_end: str | None = Field(default=None, description="YYYY-MM-DD or null")
    keywords: list[str] = Field(default_factory=list, description="Search words, empty for pure period questions")


class ResearchQuery(BaseModel):
    """Recherche stage 1: turn the user's request into one web-search query."""

    query: str = Field(description="A concise web-search query (keywords, no full sentence)")


class Selection(BaseModel):
    """Stage 2 of target resolution: pick one candidate id (or none)."""

    selected_id: int | None


class CleanupSuggestion(BaseModel):
    item_id: int = Field(description="id of the entry to archive, from the candidate list")
    kind: Literal["DUPLICATE", "OBSOLETE", "DONE"]
    reason: str = Field(description="One short sentence why this entry can be archived")


class CleanupSuggestions(BaseModel):
    """Weekly cleanup: deliberately allowed to be empty (lesson learned #6)."""

    suggestions: list[CleanupSuggestion] = Field(default_factory=list)
