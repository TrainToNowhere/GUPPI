"""Web research backend for the Recherche mode: DuckDuckGo snippet search.

Network egress: the search query leaves the machine — this is the only feature
that talks to the internet. The dependency is optional (extras); the lazy import
keeps the app running without it and lets the mode report itself unavailable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import ChatMessage
from guppi.i18n import t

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


class SearchFailed(RuntimeError):
    """The web search brought nothing, with the honest reason as its message.

    ddgs says "No results found." both when the engines found nothing and when
    they refused an automated call with an empty page — DuckDuckGo answers such
    a call with HTTP 202 now and then (journal E121, GUPPI #1498). The two cannot
    be told apart here, so the message names both instead of claiming the web
    has nothing.
    """


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


def search(query: str, max_results: int = MAX_RESULTS) -> list[SearchResult]:
    """Run a DuckDuckGo text search. Raises ResearchUnavailable if ddgs is missing."""
    try:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException
    except ImportError as error:
        # A broken wheel on the phone said `dlopen failed: library libxslt.so not found` (task 1674). The reader gets
        # a sentence; the linker's words stay in the traceback, where they belong.
        raise ResearchUnavailable(t("research.unavailable")) from error

    try:
        rows = DDGS().text(query, max_results=max_results) or []
    except TimeoutException as error:
        raise SearchFailed(t("research.failed.timeout")) from error
    except RatelimitException as error:
        # ddgs 9.16 folds engine refusals into "No results found." and never raises
        # this; kept for a version that names a refusal (review of E121).
        raise SearchFailed(t("research.failed.refused")) from error
    except DDGSException as error:
        if "No results found" in str(error):
            raise SearchFailed(t("research.failed.empty", query=query)) from error
        raise SearchFailed(t("research.failed.other", reason=str(error))) from error

    results: list[SearchResult] = []
    for row in rows:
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
