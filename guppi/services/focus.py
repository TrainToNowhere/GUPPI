""""What am I busy with?" — answered from the tags, without a model.

Like the open-task list (services/tasklist.py) this is a lookup, not a
generation: the topics of the last two weeks are counted in the database
(services/topics.py) and written out as a short answer — exact, instant, and
the same with Ollama switched off. A model asked the same question would
summarize a sample of entries and guess; the tags already know.

The trigger is narrow on purpose: only a sentence that *opens* as a question
and asks for the user's own focus or topics counts. "Themen für das Meeting
sammeln" is a task and stays one.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from guppi.i18n import t
from guppi.services import topics
from guppi.services.stats_period import Window

DAYS = 14
TOPIC_LIMIT = 5
DORMANT_LIMIT = 3
TREND_SIGNS = {"new": "•", "rising": "↑", "falling": "↓"}

_OPENER = re.compile(r"^(?:woran|was|womit|welche[rns]?|zeig|zeige|what|which|show)\b", re.IGNORECASE)
_ASK = re.compile(
    r"""
    \b(?:
        woran\s+arbeite\s+ich
      | was\s+beschäftigt\s+mich
      | womit\s+beschäftige\s+ich\s+mich
      | welche\s+themen\s+(?:habe|hab)\s+ich
      | (?:was\s+sind|zeige?(?:\s+mir)?)\s+meine\s+themen
      | what\s+am\s+i\s+working\s+on
      | what(?:'s|\s+is)\s+on\s+my\s+mind
      | (?:what|which)\s+are\s+my\s+topics
      | show(?:\s+me)?\s+my\s+topics
      | what\s+keeps\s+me\s+busy
    )\b
    """,
    re.IGNORECASE | re.VERBOSE,
)


# The question is short; a longer input that merely starts with it is a
# dictation whose other words are entries and must reach the capture.
MAX_WORDS = 10


def is_request(text: str) -> bool:
    """Only an input that *is* the question: it opens with it, holds nothing
    after its question mark, and stays short (review 2026-11-23: a dictation
    opening with "Woran arbeite ich gerade?" lost the tasks that followed)."""
    sentence = " ".join((text or "").split())
    head, mark, rest = sentence.partition("?")
    if mark and rest.strip():
        return False
    if len(sentence.split()) > MAX_WORDS:
        return False
    return bool(_OPENER.match(head) and _ASK.search(head))


def _window(now: datetime) -> Window:
    end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    start = end - timedelta(days=DAYS)
    return Window("focus", start, end, start - (end - start))


def _topic_line(row: dict) -> str:
    sign = TREND_SIGNS.get(row["trend"], "")
    head = f"**{row['tag']}**" + (f" {sign}" if sign else "")
    # Only what is there: "0 erledigt" is a word that says nothing.
    figures = " · ".join(
        t(f"focus.{key}", n=row[key]) for key in ("created", "closed", "open") if row[key]
    )
    with_ = t("focus.with", names=", ".join(row["neighbours"])) if row["neighbours"] else ""
    return f"- {head} — {figures}" + (f" · {with_}" if with_ else "")


def _dormant_part(row: dict) -> str:
    return t("focus.dormant.one", tag=row["tag"], open=row["open"], days=row["quiet_days"])


def summary(now: datetime | None = None) -> dict:
    """A chat message shaped like every other: it creates and changes nothing."""
    now = now or datetime.now()
    data = topics.topics(_window(now), now)
    active = data["active"][:TOPIC_LIMIT]
    dormant = data["dormant"][:DORMANT_LIMIT]
    if not active and not dormant:
        answer = t("focus.none")
    else:
        parts = [t("focus.head", days=DAYS)]
        parts.append("\n".join(_topic_line(row) for row in active) if active else t("focus.quiet"))
        if dormant:
            parts.append(t("focus.dormant", list="; ".join(_dormant_part(row) for row in dormant)))
        parts.append(t("focus.source"))
        answer = "\n\n".join(parts)
    return {"answer": answer, "created": [], "links_created": 0, "applied": [], "unresolved": []}
