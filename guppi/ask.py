"""Question mode (§5): from a question to an answer written from the user's own data.

Moved out of pipeline.py (03.12.2026, the user's wish for a clearer structure): what the
question asks for (a period, a subject, a filter), which entries answer it, and the one
answer call. `Pipeline.process_ask` is the entry point; it hands the work to `AskPath`.
The question is read by `Pipeline._resolve_query`, which the review mode shares.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from guppi.db.models import Item, ItemType
from guppi.llm import prompts
from guppi.llm.schemas import AskQuery
from guppi.pipeline import (
    _TAG_WORD,
    EmptyAnswer,
    _context_block,
    _hashtags,
    _has_temporal_reference,
    _merge_tags,
    _model,
    _tag_of,
)
from guppi.services import agenda, app_help
from guppi.services import items as items_service
from guppi.services import query as entry_query
from guppi.services import summaries

if TYPE_CHECKING:
    from guppi.pipeline import Pipeline


DEFAULT_ASK_HORIZON = timedelta(days=14)
# How far back a question without a period looks for what is due.
DEFAULT_ASK_LOOKBACK = timedelta(days=1)
# ... and how far back it looks for what was *added*, which is a different and
# usually shorter history than the schedule's.
DEFAULT_ASK_RECENT = timedelta(days=7)
# A span of a day or two is a "what happened" question ("today", "yesterday"),
# where the entries added count as much as the ones due. A longer span is a
# schedule question, and an empty schedule there is a real answer: "nothing is
# due in August" must not become "in August you added twenty entries".
ASK_WHAT_HAPPENED_SPAN = timedelta(days=2)
# How many entries the request behind a question may add to the data block.
# The answer has to fit into the model's window; a request that matches
# everything must not push the day out of it.
EXTRA_MATCHES = 30


# What a question names as a period beyond the capture's own words (which look
# ahead: "nächste Woche"): "letzte Woche", "diesen Monat", "dieses Jahr", "in den
# letzten drei Tagen", "seit …". Only Ask reads it — the capture's guard keeps its
# rule (E134).
_ASK_PERIOD = re.compile(
    r"\b(?:letzte[nmrs]?|vorige[nmrs]?|vergangene[nmrs]?|diese[nmrs]?|nächste[nmrs]?|naechste[nmrs]?|"
    r"kommende[nmrs]?|last|previous|this|next)\s+(?:woche|monat|jahr|quartal|week|month|year|quarter)\b"
    r"|\bin\s+den\s+letzten\s+(?:\d{1,3}|\w+)\s+(?:tag(?:en)?|woche(?:n)?|monat(?:en)?)\b"
    r"|\b(?:seit|since)\s+\w+"
    r"|\b(?:heuer|neulich|kürzlich|kuerzlich|recently)\b",
    re.IGNORECASE,
)


def _asks_about_time(text: str) -> bool:
    """Does the question itself name a date or a period? Without one, a period
    the model read into it is dropped: 15 of 29 periods in E134 had none."""
    return _has_temporal_reference(text) or bool(_ASK_PERIOD.search(text or ""))


# Kinds that carry no due date in practice (2026-11-26: 0 of 326 notes, 0 of 39
# ideas in the user's data). A period in a question about them is when they
# were written — "type = NOTE and due = today" found nothing (E90).
_UNDATED_KINDS = (ItemType.NOTE, ItemType.IDEA)


# How many of the entries an answer is read from the chat names (task 1523); the rest is counted.
FOUND_SHOWN = 5


def found_entries(items: list[Item], close: set[int] | None = None) -> dict:
    """The first entries of the data block, in its order, and how many there are.

    With `close` (a ranked search) only the hits near the best are named — the search always brings 20, and on the
    user's own question 11 of 12 read were strangers (E164–E165). The answer model still reads every one.
    """
    shown = [item for item in items if item.id in close] if close else []
    return {
        "entries": [
            {
                "id": item.id, "title": item.title, "type": item.type.value,
                # The last summary, marked when it came from another text (the user, 2026-12-05, task 1671).
                "summary": summaries.shown(item), "summary_stale": summaries.stale(item),
            }
            for item in (shown or items)[:FOUND_SHOWN]
        ],
        "total": len(items),
        "best": bool(shown),
    }


class AskPath:
    """One question on its way to an answer; the pipeline lends its model client."""

    def __init__(self, pipeline: Pipeline):
        self.pipeline = pipeline

    def _ask_data(
        self,
        query: AskQuery,
        start: datetime | None,
        end: datetime | None,
        now: datetime,
    ) -> list[Item]:
        """The entries a question is answered from.

        A period can mean two things, and the app has to know which: *when an
        entry is due* or *when it was added*. Asking "what did I capture today"
        against due dates answers "nothing" while this morning's five entries
        sit in the database — an entry that was just typed usually has no due
        date at all, and a period filter on `due_at` cannot see it.

        An entry without a due date therefore never shows up in a schedule
        question, but it does show up when the question is about adding.
        """
        filtered = bool(query.categories or query.tags)
        if start is None and end is None and not query.keywords and not filtered:
            # "What is new?" — no period, no topic. Both readings of the last
            # days, because a question like that is answered by whatever came
            # in, not by whatever was scheduled.
            return self._sorted(
                agenda.list_between(now - DEFAULT_ASK_LOOKBACK, now + DEFAULT_ASK_HORIZON)
                + agenda.created_between(now - DEFAULT_ASK_RECENT, now),
                query,
            )

        fetched: list[Item] = []
        span: tuple[datetime, datetime] | None = None
        if start is not None or end is not None:
            span = (start or now - DEFAULT_ASK_LOOKBACK, end or now + DEFAULT_ASK_HORIZON)
            fetched = (
                agenda.created_between(*span)
                if query.about == "created"
                else agenda.list_between(*span)
            )
        found = {item.id: item for item in fetched + agenda.search(query.keywords)}
        if (
            not found
            and span is not None
            and query.about == "due"
            and span[1] - span[0] <= ASK_WHAT_HAPPENED_SPAN
        ):
            # The router does not always get `about` right ("what did I capture
            # today" comes back as a due question). A day whose schedule is
            # empty, read the other way, beats an answer made of nothing.
            found = {item.id: item for item in agenda.created_between(*span)}
        if filtered:
            # A category or a tag is a restriction, not another search term:
            # "what is open in Arbeit?" wants that category, and "this week in
            # Arbeit" wants the two together — not everything the period holds
            # plus everything that carries the tag.
            if span is None and not query.keywords:
                # Nothing else was asked for: the filter is the whole question,
                # so it has to fetch its entries itself.
                found = {item.id: item for item in agenda.filter_items(query.categories, query.tags)}
            else:
                found = {
                    item_id: item
                    for item_id, item in found.items()
                    if agenda.matches_filters(item, query.categories, query.tags)
                }
        return self._sorted(list(found.values()), query)

    @staticmethod
    def _hybrid_hits(raw_text: str, query: AskQuery, start, end) -> list:
        """Search by words and meaning — for a subject question, or a period
        question that also names a subject (keywords); never for a filter or a
        "what did I add" list. Only once the vector index is complete; otherwise
        [] and the old way runs."""
        if query.about == "created" or query.categories or query.tags:
            return []
        if (start is not None or end is not None) and not query.keywords:
            return []  # "Was steht am Freitag an?" is a list of the day, not a search
        try:
            from guppi.services import retrieval, vector_index
        except ImportError:  # no numpy (the phone app, #1634): no index, the keywords answer
            return []
        if not vector_index.ready():
            return []
        try:
            return retrieval.search(raw_text)
        except Exception:  # noqa: BLE001 — a broken index must not cost an answer
            logging.getLogger(__name__).warning("hybrid search failed, keywords instead", exc_info=True)
            return []

    @staticmethod
    def _items_in_order(item_ids: list[int]) -> list[Item]:
        found = {item.id: item for item in (items_service.get(item_id) for item_id in item_ids) if item is not None}
        return [found[item_id] for item_id in item_ids if item_id in found]

    @staticmethod
    def _sorted(items: list[Item], query: AskQuery) -> list[Item]:
        """Newest first for a question about adding; otherwise by due date, with
        the undated ones after the dated — a list a model reads in one go."""
        by_id = {item.id: item for item in items}  # the same entry can arrive twice
        if query.about == "created":
            return sorted(by_id.values(), key=lambda i: i.created_at, reverse=True)
        return sorted(by_id.values(), key=lambda i: (i.due_at is None, i.due_at or i.created_at))

    def process(
        self, raw_text: str, now: datetime | None = None, context: list[Item] | None = None
    ) -> dict:
        """Question mode (§5): resolve period/keywords, fetch data, answer from data.

        Attached entries (`context`) stand in a section of their own ahead of
        the data the question found, and are not repeated in it.
        """
        now = now or datetime.now()
        context = context or []
        query, start, end = self.pipeline._resolve_query(raw_text, now)
        if (start or end) and not _asks_about_time(raw_text):
            # The model read a period into a question that names none (E134: 15 of 29).
            start = end = None
        if (start or end) and query.about == "due" and entry_query.type_from_text(raw_text) in _UNDATED_KINDS:
            query = query.model_copy(update={"about": "created"})
        # Two ways a question names a tag without the model being reliable
        # about it: it is written as "#kunde", or the question says "Tag" and
        # names a word that this organizer actually uses as a tag. Without the
        # word "Tag" a known tag is only a subject: "etwas zu KI" wants every
        # entry about KI, not only the ones that happen to carry the tag.
        used = agenda.known_tags() if _TAG_WORD.search(raw_text) else set()
        named = [
            keyword for keyword in query.keywords if _tag_of(keyword) in used
        ]
        typed = [*_hashtags(raw_text), *named]
        if typed:
            query = query.model_copy(update={"tags": _merge_tags(query.tags, typed)})
        # A question about a subject, not a period or a filter, is searched by its
        # own words and meaning (E132: 84 of 120 found vs 58 by colibri's
        # keywords); best first, and each entry brings its best passage.
        hits = self._hybrid_hits(raw_text, query, start, end)
        passages = {hit.item_id: hit.passage for hit in hits if hit.passage}
        if hits and (start or end):
            # A period and a subject: the window's entries, then what words and meaning found (E134).
            in_window = self._sorted(self._ask_data(query, start, end, now), query)
            seen = {item.id for item in in_window}
            items = in_window + [item for item in self._items_in_order([hit.item_id for hit in hits])
                                 if item.id not in seen]
        elif hits:
            items = self._items_in_order([hit.item_id for hit in hits])
        else:
            items = self._ask_data(query, start, end, now)
        # The request behind the question, written down and run against the
        # database — not against a model. What it returns joins the data the
        # answer is written from, so the request and the answer describe the
        # same entries.
        request, matched = self._entry_request(raw_text, query, start, end)
        # After a ranked search the request only filters: its extra entries never held a target the search had
        # missed (E165, 64 questions) but added a median of 20–30 strangers to the data.
        ranked = bool(hits) and start is None and end is None
        extra = [] if ranked else self._extra(matched, items)
        # Hybrid hits keep their rank: the first entries get the room in the data block.
        items = items + extra if hits else self._sorted(items + extra, query)
        # The question names a kind and a state ("offene Aufgaben", "im Wiki");
        # an entry of another kind or state is not part of the answer, however
        # well its words match.
        items = [item for item in items if entry_query.holds_kind_and_state(item, request)]
        attached = {item.id for item in context}
        items = [item for item in items if item.id not in attached]
        period_line = ""
        if start is not None or end is not None:
            period_line = (
                f"Period: {prompts.format_date(start) if start else '…'}"
                f" to {prompts.format_date(end) if end else '…'}"
                f" (the date the entries are {'added' if query.about == 'created' else 'due'})\n"
            )
        # A subject question without a period ("Wo ist der Ersatzschlüssel?")
        # does not ask when: given the added date, the small model appended
        # "wurde am … hinzugefügt" to 4 of 5 fact answers (live, E43).
        fact_lookup = bool(query.keywords) and not period_line and query.about != "created"
        # The entries the answer is read from, shown while the model still reads (task 1523): an Ask
        # takes minutes on colibri, the search one second.
        found = found_entries(items, {hit.item_id for hit in hits if hit.close} if ranked else None)
        if self.pipeline.on_found is not None:
            self.pipeline.on_found(found)
        # A question about the app itself ("Wie lege ich eine Serie an?") gets the FAQ answers that fit, next to
        # whatever entries the search found (E78).
        help_entries = app_help.relevant(raw_text)
        # The searched words pick the passage of a long note the model sees (E122).
        data = agenda.format_items(
            items, include_status=True, include_created=not fact_lookup, include_notes=True, keywords=query.keywords,
            passages=passages, ranked=ranked,
        )
        user = (
            f"{prompts.current_date_line(now)}\nQuestion: {raw_text}\n"
            f"{_context_block(context)}\n"
            f"{app_help.block(help_entries)}"
            f"{period_line}Data:\n"
            f"{data}"
        )
        answer = self.pipeline.client.generate(
            "ask_answer",
            prompts.load("ask_answer"),
            user,
            _model(),
            on_token=self.pipeline.on_token,
        )
        if not (answer or "").strip():
            # Lived in (E89): colibri streamed nothing for 5.6 minutes before it
            # died, and the blank answer stood as DONE — no text, no retry.
            raise EmptyAnswer(f"the answer model ({_model()}) returned no text")
        summary = {"answer": answer, "found": found}
        # A question about the app is no request to the database: "How do I record a meeting?" is not "every
        # appointment", whatever the request builder read into the word.
        if request.clause() and not help_entries:
            summary["query"] = request.clause()
            if not ranked:  # after a search the request only filtered; its count was not what was read (E166)
                summary["query_count"] = len(matched)
        return summary

    def _entry_request(
        self,
        raw_text: str,
        query,
        start: datetime | None,
        end: datetime | None,
    ) -> tuple[entry_query.Query, list[Item]]:
        """The backend request the question asks for, and what it returns.

        Built from the resolved question (keywords, categories, tags, the
        period) and from the wording of the question itself (the type, the
        state, the subject). It is run against the database, so the result is
        exact — and it is the request the chat shows, not a description of one.
        """
        # A keyword that turned out to be a tag is a tag: asking for it twice
        # would narrow the request to entries that carry the word in the title
        # *and* the tag.
        used_as_tag = {tag.casefold() for tag in query.tags}
        keywords = [
            keyword
            for keyword in query.keywords
            if keyword.lstrip("#").casefold() not in used_as_tag
        ]
        request = entry_query.build(
            raw_text,
            keywords=keywords,
            categories=query.categories,
            tags=query.tags,
            period_start=start.strftime("%Y-%m-%d") if start else None,
            period_end=end.strftime("%Y-%m-%d") if end else None,
            about=query.about,
        )
        return entry_query.resolve(raw_text, request)

    @staticmethod
    def _extra(matched: list[Item], known: list[Item]) -> list[Item]:
        """The entries the request found that the period did not.

        Bounded on purpose: the answer has to fit into the model's window, and
        a request that matches everything must not push the day out of it.
        """
        seen = {item.id for item in known}
        extra = [item for item in matched if item.id not in seen]
        return extra[:EXTRA_MATCHES]
