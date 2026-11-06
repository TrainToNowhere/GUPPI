"""Web research backend for the Recherche mode: DuckDuckGo snippet search.

Network egress: the search query leaves the machine — this is the only feature
that talks to the internet. The dependency is optional (extras); the lazy import
keeps the app running without it and lets the mode report itself unavailable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select

from mindunload.db.engine import session
from mindunload.db.models import ChatMessage

MAX_RESULTS = 6

# The heading the research result gets in the notes of the entry.
NOTE_HEADING = "## Recherche"

# Words that say: this cannot be answered from what the organizer knows.
# The check is cheap and runs before the model is asked at all — a capture
# that is a task, an appointment or a note must not cost a call.
RESEARCH_MARKERS = re.compile(
    r"\b(?:recherche|research|aktuelle[nmrs]?|aktuellen|latest|neueste[nmrs]?|"
    r"markt(?:lage|preise?)?|preis(?:e|en)?|kosten|version|vergleich|unterschied|"
    r"empfehlung|beste[nmrs]?|wie\s+funktioniert|how\s+(?:does|do|to)|"
    r"what\s+is|why\s+is|erklärung|überblick|fact(?:s)?)\b",
    re.IGNORECASE,
)


class ResearchUnavailable(RuntimeError):
    """The optional web-search dependency (ddgs) is not installed."""


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


def search(query: str, max_results: int = MAX_RESULTS) -> list[SearchResult]:
    """Run a DuckDuckGo text search. Raises ResearchUnavailable if ddgs is missing."""
    try:
        from ddgs import DDGS
    except ImportError as error:
        raise ResearchUnavailable(str(error)) from error

    results: list[SearchResult] = []
    for row in DDGS().text(query, max_results=max_results) or []:
        url = (row.get("href") or row.get("url") or "").strip()
        if not url:
            continue
        results.append(
            SearchResult(
                title=(row.get("title") or url).strip(),
                url=url,
                snippet=(row.get("body") or row.get("snippet") or "").strip(),
            )
        )
    return results


def format_results(results: list[SearchResult]) -> str:
    """Numbered block fed to the model; the numbers double as citation markers."""
    return "\n\n".join(
        f"[{i}] {r.title}\nURL: {r.url}\n{r.snippet}" for i, r in enumerate(results, 1)
    )


def may_need_research(text: str) -> bool:
    """Could this message need a web research?

    A first, cheap look at the message: a question, or a word that points at
    facts the organizer cannot know. The model decides afterwards — this only
    keeps the ordinary capture free of an extra call.
    """
    body = (text or "").strip()
    if not body:
        return False
    if RESEARCH_MARKERS.search(body):
        return True
    return "?" in body


def as_note(answer: str, sources: list[SearchResult] | None = None) -> str:
    """The research result as a note for the entry it belongs to."""
    parts = [NOTE_HEADING, "", (answer or "").strip()]
    if sources:
        parts += ["", "**Quellen:**"]
        parts += [f"- [{source.title}]({source.url})" for source in sources]
    return "\n".join(parts).strip()


def latest_summary(limit: int = 20) -> dict | None:
    """The newest chat message that carries a research result.

    The app uses it to say the research is done — the user may be looking at
    another page, and the answer is in the notes of an entry they do not have
    open.
    """
    with session() as s:
        rows = list(
            s.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(limit)).all()
        )
    for message in rows:
        summary = message.summary_json or {}
        found = summary.get("research")
        if found:
            return {
                "message_id": message.id,
                "item_id": found.get("item_id"),
                "title": found.get("title") or "",
                "query": found.get("query") or "",
            }
    return None
