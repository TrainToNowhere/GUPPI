"""Capture processing pipeline (§5): router → small single-purpose calls.

Stage 1 classifies the input (new items / commands / question). Stage 2 runs
one small schema-constrained call per aspect. Command targets are resolved
hybrid: deterministic full-text search first, a tiny selection call only when
several candidates remain. Commands are applied only on a sure hit
(lesson learned #5); everything else is reported as unresolved.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Callable

from sqlalchemy import String, cast, or_, select

from mindunload.db.engine import session
from mindunload.db.models import Item, ItemLink, ItemType, LinkRelation, Priority
from mindunload.llm import prompts
from mindunload.llm.client import DEFAULT_NUM_CTX, LlmClient
from mindunload.i18n import t
from mindunload.llm.schemas import (
    AskQuery,
    ParsedCommand,
    ParsedCommands,
    ParsedItem,
    ParsedItems,
    ResearchQuery,
    RouterResult,
    Selection,
)
from mindunload.services import agenda
from mindunload.services import items as items_service
from mindunload.services import research
from mindunload.services import settings

MAX_PAST = timedelta(days=366)
MAX_FUTURE = timedelta(days=5 * 366)
MAX_SELECTION_CANDIDATES = 10


DEFAULT_ASK_HORIZON = timedelta(days=14)
DEFAULT_REVIEW_SPAN = timedelta(days=7)

# Outcomes of a single command, see Pipeline._apply_command.
APPLIED = "applied"
NO_TARGET = "no_target"
INVALID = "invalid"

# Commands that must never be re-read as "then it is a new entry": an entry
# that is to be deleted or ticked off is by definition not one to create.
RESCUE_EXEMPT_ACTIONS = frozenset({"DELETE", "COMPLETE"})


def _model() -> str:
    return settings.get("model_standard") or settings.DEFAULT_MODEL


def _quality_model() -> str:
    return settings.get("model_quality") or _model()


def _router_model() -> str:
    """Stage 1 may run on a smaller model than the extraction it routes to."""
    return settings.get("model_router") or _model()


def _user_message(raw_text: str, now: datetime) -> str:
    return f"{prompts.current_date_line(now)}\nInput: {raw_text}"


def _resolve_due(due_date: str | None, due_time: str | None) -> tuple[datetime | None, bool]:
    """Combine model-provided date/time strings. Returns (value, plausible)."""
    if not due_date:
        return None, True
    try:
        day = datetime.strptime(due_date, "%Y-%m-%d").date()
        clock = datetime.strptime(due_time, "%H:%M").time() if due_time else time(0, 0)
    except ValueError:
        return None, False
    value = datetime.combine(day, clock)
    now = datetime.now()
    if value < now - MAX_PAST or value > now + MAX_FUTURE:
        return value, False
    return value, True


# Context window for a meeting. Ollama drops silently whatever does not fit,
# and dropping is exactly what the meeting prompt forbids — so the window is
# sized from the transcript instead of left at the default. ~3 characters per
# token is the pessimistic end for German; the room for the answer on top is
# generous because the page may be long.
CHARS_PER_TOKEN = 3
MEETING_ANSWER_TOKENS = 4096
MAX_NUM_CTX = 32768


def meeting_num_ctx(transcript: str) -> int:
    """How much context the transcript needs, within what a desktop can hold."""
    needed = len(transcript) // CHARS_PER_TOKEN + MEETING_ANSWER_TOKENS
    return max(DEFAULT_NUM_CTX, min(needed, MAX_NUM_CTX))


def split_title(text: str, now: datetime) -> tuple[str, str]:
    """Take the page's title off its first line.

    The meeting prompt asks for `# Titel` first; a model that forgets the hash
    still puts the title on line one, and one that forgets both leaves us the
    date. The title is stored separately because the wiki entry needs one, and
    it is removed from the body so the page does not carry it twice.
    """
    lines = text.strip().splitlines()
    first = lines[0].strip() if lines else ""
    if first.startswith("#"):
        return first.lstrip("#").strip() or t("meeting.title.fallback", date=now.strftime("%d.%m.%Y")), "\n".join(
            lines[1:]
        ).strip()
    if first and len(first) <= 120 and not first.endswith((".", "!", "?")) and len(lines) > 1:
        return first, "\n".join(lines[1:]).strip()
    return t("meeting.title.fallback", date=now.strftime("%d.%m.%Y")), text.strip()


class Pipeline:
    def __init__(self, client: LlmClient, on_token: Callable[[str], None] | None = None):
        self.client = client
        # Where the visible answer is streamed to while it is being written.
        # Only the free-text generations use it; the schema-constrained calls in
        # between produce nothing a user would want to watch.
        self.on_token = on_token

    def process(self, raw_text: str, capture_id: int | None = None, now: datetime | None = None) -> dict:
        """Run the full capture pipeline; returns the chat summary dict."""
        now = now or datetime.now()
        route = self.client.structured(
            "router", prompts.load("router", with_language_rule=False),
            _user_message(raw_text, now), RouterResult, _router_model(),
        )
        summary: dict = {"created": [], "links_created": 0, "applied": [], "unresolved": []}

        extracted = route.new_items or not (route.commands or route.question)
        if extracted:
            # Default to item extraction when the router matched nothing —
            # capturing too much beats silently dropping input.
            parsed = self._parse_items(raw_text, now)
            self._apply_items(parsed, capture_id, summary)
        if route.commands:
            parsed_commands = self.client.structured(
                "parse_commands", prompts.load("parse_commands"),
                _user_message(raw_text, now), ParsedCommands, _model(),
            )
            # Commands change EXISTING entries. Anything created by this very
            # capture is off limits: a mixed input made the model invent a
            # command against the note it had just dictated (measured), and
            # letting that through corrupts a brand-new entry.
            protected = {entry["id"] for entry in summary["created"]}
            missing_target = False
            for command in parsed_commands.commands:
                outcome = self._apply_command(command, summary, protected)
                missing_target = missing_target or (
                    outcome == NO_TARGET and command.action not in RESCUE_EXEMPT_ACTIONS
                )
            if not extracted and not summary["applied"] and missing_target:
                # A command that schedules or renames something which does not
                # exist is usually a new entry the router misread: "termin:
                # heute 14:35, MindUnloadDesktop testen" comes back as SET_DUE
                # against an entry that was never there (measured with the
                # small router model), and the capture would be dropped.
                # Recording it beats losing it — undo is one click away.
                # DELETE and COMPLETE are exempt: turning "weg damit" into a
                # brand-new entry is the one guess that is never right.
                self._apply_items(self._parse_items(raw_text, now), capture_id, summary)
                if summary["created"]:
                    # It was a new entry after all; the failed command was the
                    # misreading, not something the user needs to see.
                    summary["unresolved"] = []
        if route.question:
            # A question inside a capture still deserves an answer; the ASK
            # pipeline fetches its own data, so this is independent of the above.
            summary.update(self.process_ask(raw_text, now))
        return summary

    # --- ask / review ------------------------------------------------------

    def _resolve_query(self, raw_text: str, now: datetime) -> tuple[datetime | None, datetime | None, list[str]]:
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
        return start, end, query.keywords

    def process_ask(self, raw_text: str, now: datetime | None = None) -> dict:
        """Question mode (§5): resolve period/keywords, fetch data, answer from data."""
        now = now or datetime.now()
        start, end, keywords = self._resolve_query(raw_text, now)
        if start is None and end is None and not keywords:
            start, end = now - timedelta(days=1), now + DEFAULT_ASK_HORIZON
        items: dict[int, object] = {}
        if start is not None or end is not None:
            for item in agenda.list_between(start or now - timedelta(days=1), end or now + DEFAULT_ASK_HORIZON):
                items[item.id] = item
        for item in agenda.search(keywords):
            items[item.id] = item
        period_line = ""
        if start is not None or end is not None:
            period_line = (
                f"Period: {prompts.format_date(start) if start else '…'}"
                f" to {prompts.format_date(end) if end else '…'}\n"
            )
        user = (
            f"{prompts.current_date_line(now)}\nQuestion: {raw_text}\n\n"
            f"{period_line}Data:\n{agenda.format_items(list(items.values()), include_status=True)}"
        )
        answer = self.client.generate(
            "ask_answer", prompts.load("ask_answer"), user, _model(), on_token=self.on_token
        )
        return {"answer": answer}

    def process_review(self, raw_text: str, now: datetime | None = None) -> dict:
        """Review mode: markdown report over a period, from real period data."""
        now = now or datetime.now()
        start, end, _ = self._resolve_query(raw_text, now)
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
        return {"answer": answer}

    # --- meetings ----------------------------------------------------------

    def process_meeting(self, raw_text: str, now: datetime | None = None) -> dict:
        """Condense a meeting transcript into a wiki draft. Creates nothing.

        The one pipeline whose result is a *proposal*: the draft goes back into
        the chat, the user edits it there and accepts it (services/meeting.py).
        Nothing is written to the wiki behind their back, because a transcript
        is long enough that nobody would notice what a model got wrong.

        The whole transcript goes into one call — a meeting summarized in
        chunks loses exactly what the prompt is there to preserve, the thread
        running through it. Long recordings therefore need a model whose
        context window fits them; that is the quality model's job.
        """
        now = now or datetime.now()
        user = (
            f"Recording date: {prompts.format_date(now)}, time {now.strftime('%H:%M')}.\n\n"
            f"Transcript:\n{raw_text}"
        )
        # Streamed like the other free-text generations, so a summary that takes
        # a minute is visibly being written rather than apparently hung.
        text = self.client.generate(
            "meeting_notes",
            prompts.load("meeting_notes"),
            user,
            _quality_model(),
            on_token=self.on_token,
            num_ctx=meeting_num_ctx(raw_text),
        ).strip()
        title, body = split_title(text, now)
        return {"meeting": {"title": title, "text": body}}

    # --- research (web) --------------------------------------------------

    def process_research(self, raw_text: str, now: datetime | None = None) -> dict:
        """Recherche mode: derive a search query, hit the web, answer from results.

        This is the only pipeline that leaves the machine. The search query is
        model-generated but the answer is synthesized strictly from the fetched
        snippets, and every source is listed so the user can verify it."""
        now = now or datetime.now()
        query = self.client.structured(
            "research_query", prompts.load("research_query", with_language_rule=False),
            _user_message(raw_text, now), ResearchQuery, _model(),
        ).query.strip() or raw_text.strip()

        results = research.search(query)
        if not results:
            return {"answer": t("research.none", query=query), "research_query": query, "sources": []}

        user = (
            f"{prompts.current_date_line(now)}\nQuestion: {raw_text}\n"
            f"Search query used: {query}\n\n"
            f"Search results:\n{research.format_results(results)}"
        )
        answer = self.client.generate(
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

    def _parse_items(self, raw_text: str, now: datetime) -> ParsedItems:
        system = prompts.load("parse_items")
        user = _user_message(raw_text, now)
        parsed = self.client.structured("parse_items", system, user, ParsedItems, _model())

        implausible = [
            f"{item.title}: {item.due_date} {item.due_time or ''}"
            for item in parsed.items
            if not _resolve_due(item.due_date, item.due_time)[1]
        ]
        if implausible:
            # Semantic repair retry (§5): implausible resolved dates go back once.
            user += (
                "\nThese resolved dates are implausible (wrong year or too far away), "
                "please fix them: " + "; ".join(implausible)
            )
            parsed = self.client.structured("parse_items_repair", system, user, ParsedItems, _model())
        return parsed

    @staticmethod
    def _dedupe_series(items: list[ParsedItem]) -> tuple[list[ParsedItem], dict[int, int]]:
        """One entry per series, never one per occurrence (lesson learned #4).

        The prompt says so and 8B models still split a series into occurrences
        (measured: "jeden zweiten Dienstag Team-Retro" produced two entries), so
        the rule is enforced here too: same title + same rule = same series, and
        the earliest occurrence becomes the next due date.

        Returns the kept items and a map from old to new index, so links that
        pointed at a dropped occurrence follow the series entry instead.
        """
        kept: list[ParsedItem] = []
        index_map: dict[int, int] = {}
        by_series: dict[tuple[str, str], int] = {}
        for old_index, item in enumerate(items):
            key = (item.title.strip().lower(), (item.recurrence or "").strip().lower())
            existing = by_series.get(key) if item.recurrence else None
            if existing is None:
                if item.recurrence:
                    by_series[key] = len(kept)
                index_map[old_index] = len(kept)
                kept.append(item)
                continue
            index_map[old_index] = existing
            series = kept[existing]
            if (item.due_date or "") < (series.due_date or ""):
                series.due_date, series.due_time = item.due_date, item.due_time
        return kept, index_map

    def _apply_items(self, parsed: ParsedItems, capture_id: int | None, summary: dict) -> None:
        created: list[Item] = []
        parsed.items, index_map = self._dedupe_series(parsed.items)
        for parsed_item in parsed.items:
            due_at, plausible = _resolve_due(parsed_item.due_date, parsed_item.due_time)
            if not plausible:
                due_at = None  # repair retry already happened; drop rather than store nonsense
            item = items_service.create(
                type=ItemType(parsed_item.type),
                title=parsed_item.title,
                notes=parsed_item.notes,
                category=parsed_item.category,
                tags=[tag.strip().lower() for tag in parsed_item.tags if tag.strip()],
                due_at=due_at,
                priority=Priority(parsed_item.priority) if parsed_item.priority else None,
                recurrence=parsed_item.recurrence,
                source_capture_id=capture_id,
            )
            created.append(item)
            summary["created"].append({"id": item.id, "type": item.type.value, "title": item.title})

        link_keys = []
        with session() as s:
            for link in parsed.links:
                # Indices are into the model's original list; dedupe may have moved them.
                a_index = index_map.get(link.a_index, -1)
                b_index = index_map.get(link.b_index, -1)
                if 0 <= a_index < len(created) and 0 <= b_index < len(created):
                    if a_index == b_index:
                        continue
                    key = (created[a_index].id, created[b_index].id, link.relation)
                    s.merge(ItemLink(a_id=key[0], b_id=key[1], relation=LinkRelation(key[2])))
                    link_keys.append(key)
        summary["links_created"] = len(link_keys)
        summary["link_keys"] = [[a, b, r] for a, b, r in link_keys]

    # --- commands ----------------------------------------------------------

    def _search_candidates(self, terms: list[str], protected: set[int] | None = None) -> list[Item]:
        terms = [term for term in terms if term.strip()]
        if not terms:
            return []

        def clauses(term: str):
            pattern = f"%{term}%"
            return or_(
                Item.title.ilike(pattern),
                Item.notes.ilike(pattern),
                Item.category.ilike(pattern),
                # tags is a JSON column; match against the serialized list
                cast(Item.tags, String).ilike(pattern),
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
            return None
        if len(candidates) == 1:
            return candidates[0]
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

    def _apply_command(
        self, command: ParsedCommand, summary: dict, protected: set[int] | None = None
    ) -> str:
        """Apply one command. Returns APPLIED, NO_TARGET (nothing matched the
        search terms) or INVALID (matched, but the command itself was unusable)
        — process() needs the difference to decide whether the input was in
        truth a new entry."""
        target = self._resolve_target(command, command.search_terms, protected)
        if target is None:
            summary["unresolved"].append(command.reason or " ".join(command.search_terms))
            return NO_TARGET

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
            due_at, plausible = _resolve_due(command.due_date, command.due_time)
            # No date on a SET_DUE means the model failed to resolve one — report
            # it, never let it through as a null that would CLEAR the due date
            # (smaller models drop the date here; see BENCHMARK-quick.md).
            if due_at is None or not plausible:
                summary["unresolved"].append(command.reason or " ".join(command.search_terms))
                return INVALID
            applied["before"] = {"due_at": target.due_at.isoformat() if target.due_at else None}
            items_service.update(target.id, due_at=due_at)
        elif command.action == "SET_RECURRENCE" and command.recurrence:
            applied["before"] = {"recurrence": target.recurrence}
            items_service.update(target.id, recurrence=command.recurrence)
        elif command.action == "LINK" and command.link_search_terms:
            # Linking TO a fresh entry is legitimate, unlike changing one.
            other = self._resolve_target(command, command.link_search_terms)
            if other is None or other.id == target.id:
                summary["unresolved"].append(command.reason)
                return INVALID
            with session() as s:
                s.merge(ItemLink(a_id=target.id, b_id=other.id, relation=LinkRelation.RELATED))
            applied["link"] = [target.id, other.id, "RELATED"]
        else:
            summary["unresolved"].append(command.reason or command.action)
            return INVALID
        summary["applied"].append(applied)
        return APPLIED
