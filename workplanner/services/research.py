"""Web research backend for the Recherche mode: DuckDuckGo snippet search.

Network egress: the search query leaves the machine — this is the only feature
that talks to the internet. The dependency is optional (extras); the lazy import
keeps the app running without it and lets the mode report itself unavailable.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_RESULTS = 6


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
