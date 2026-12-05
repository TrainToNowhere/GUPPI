"""The research names why a web search brought nothing (journal E121, GUPPI #1498).

ddgs says "No results found." both when the engines found nothing and when they
refused an automated call with an empty page (DuckDuckGo answers HTTP 202). The
app cannot tell the two apart, so it says both — never just "no results".
"""

from __future__ import annotations

import ddgs
import pytest
from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException

from conftest import FakeLlmClient
from guppi.i18n import set_language
from guppi.llm.schemas import ResearchQuery
from guppi.pipeline import Pipeline
from guppi.services import research


def _engine_raising(error):
    class Engine:
        def text(self, query, max_results=6):
            raise error

    return Engine


@pytest.fixture(autouse=True)
def german():
    set_language("de")
    yield
    set_language("de")


def test_empty_search_names_both_possibilities(monkeypatch):
    monkeypatch.setattr(ddgs, "DDGS", _engine_raising(DDGSException("No results found.")))
    with pytest.raises(research.SearchFailed) as caught:
        research.search("Schulferien Bayern 2027")
    message = str(caught.value)
    assert "Schulferien Bayern 2027" in message
    assert "abgewiesen" in message and "nichts" in message
    assert "No results found" not in message


def test_timeout_and_rate_limit_and_other_errors(monkeypatch):
    monkeypatch.setattr(ddgs, "DDGS", _engine_raising(TimeoutException("timed out")))
    with pytest.raises(research.SearchFailed, match="nicht rechtzeitig"):
        research.search("x")
    monkeypatch.setattr(ddgs, "DDGS", _engine_raising(RatelimitException("202 Ratelimit")))
    with pytest.raises(research.SearchFailed, match="abgewiesen"):
        research.search("x")
    monkeypatch.setattr(ddgs, "DDGS", _engine_raising(DDGSException("ConnectError: no route")))
    with pytest.raises(research.SearchFailed, match="nicht erreichbar: ConnectError: no route"):
        research.search("x")


def test_research_mode_fails_with_the_honest_reason(monkeypatch):
    monkeypatch.setattr(ddgs, "DDGS", _engine_raising(DDGSException("No results found.")))
    client = FakeLlmClient({"research_query": [ResearchQuery(query="vue framework")]})
    with pytest.raises(research.SearchFailed) as caught:
        Pipeline(client).process_research("Was ist Vue?")
    # The worker writes "<type>: <message>" into the failed bubble, which offers a retry.
    assert "vue framework" in str(caught.value)
    assert not any(feature == "research" for feature, _ in client.calls)


def test_a_broken_search_library_is_a_sentence_not_a_linker_message(monkeypatch):
    # The phone said "ImportError: dlopen failed: library libxslt.so not found" in the Recherche mode (task 1674).
    # The reader gets a sentence; the linker's words stay in the cause.
    import sys

    monkeypatch.setitem(sys.modules, "ddgs", None)
    with pytest.raises(research.ResearchUnavailable) as caught:
        research.search("Was kostet das Deutschlandticket?")
    message = str(caught.value)
    assert "Websuche" in message and "Suchbibliothek" in message
    assert "dlopen" not in message and "libxslt" not in message
    assert isinstance(caught.value.__cause__, ImportError)
