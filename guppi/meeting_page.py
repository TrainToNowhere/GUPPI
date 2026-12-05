"""Meeting mode: from a transcript to a wiki draft the user accepts in the chat.

Moved out of pipeline.py (03.12.2026, the user's wish for a clearer structure, as guppi/ask.py
before it): whether a transcript fits one call, the parts and their merge, the title, and the
small call for category and tags. `Pipeline.process_meeting` is the entry point; it hands the
work to `MeetingPath`. Accepting the draft lives in services/meeting.py.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING

from guppi.i18n import t
from guppi.llm import prompts
from guppi.llm.openrouter import AnswerCut
from guppi.llm.schemas import MeetingMeta, meeting_meta_schema
from guppi.pipeline import EmptyAnswer, _category_line, _model, _quality_model
from guppi.services import taxonomy

if TYPE_CHECKING:
    from guppi.pipeline import Pipeline


# A meeting longer than the window is written in parts. The window is the
# engine's (colibri sets it when the server starts); this is the line the app
# draws below it. ~3 characters per token is the pessimistic end for German;
# the room for the answer on top is generous because the page may be long.
CHARS_PER_TOKEN = 3
MEETING_ANSWER_TOKENS = 4096
# Appended to the meeting prompt when the page is written from notes instead of
# from a transcript: the format rules stay in one file and cannot drift apart
# from the ones the single-call path uses.
MERGE_RULE = """

The message does NOT contain a transcript this time. It contains the notes that
were written from consecutive parts of one meeting, in the order they were
recorded. Write the page from those notes: join what belongs together, keep the
order the meeting covered things in, and let nothing of theirs disappear — every
number, name, date and task that appears in one part's notes appears in your
page too. A part whose notes say nothing worth keeping contributes nothing.
"""

# The widest input-plus-answer this app sends in one call.
MAX_NUM_CTX = 32768


MIN_WINDOW = 4096


def meeting_window() -> int:
    """The widest input-plus-answer one meeting call may take: the app's line,
    or the server's window where that is smaller. qwen3-coder-30b was served
    with 16384 (2026-11-27): a 47-minute meeting fit 32768 and not that."""
    from guppi.llm import colibri

    served = colibri.served_context()
    # Below this no meeting fits at all; a value like that is a misreading, not a window.
    return min(MAX_NUM_CTX, served) if served and served >= MIN_WINDOW else MAX_NUM_CTX


def fits_one_window(transcript: str, window: int = MAX_NUM_CTX) -> bool:
    """Whether the transcript and the room for its page fit the window —
    the line between one call and one call per part."""
    return meeting_needed(transcript) <= window


def meeting_needed(text: str) -> int:
    """Tokens one meeting call takes at most: the prompt with its merge rule
    (the longer of the two system prompts), the text, the room for the page."""
    system = len(prompts.load("meeting_notes")) + len(MERGE_RULE)
    return (system + len(text)) // CHARS_PER_TOKEN + MEETING_ANSWER_TOKENS


# A part is sized so that the part plus the notes written from it fit a window
# comfortably: 6000 tokens of transcript (~18,000 characters, the pessimistic
# end for German) leave room for the answer and keep the KV cache small enough
# that a 4 GB card still helps.
CHUNK_CHARS = 6000 * CHARS_PER_TOKEN
# Merging the notes can itself need more than one window if a meeting was very
# long; the notes are then merged in batches and the batches merged again. Three
# rounds cover a meeting of any length that a desktop will ever record.
MAX_MERGE_ROUNDS = 3


def split_for_summary(transcript: str, limit: int | None = None) -> list[str]:
    """The transcript in pieces of at most `limit` characters.

    Cut between lines, never inside one: a line is a speaker turn or a screen
    block, and half a turn in one part and half in the next is exactly the
    boundary where content gets lost. A single line longer than the limit (a
    dictation without punctuation, or an OCR block) is cut at a sentence end.
    """
    limit = limit or CHUNK_CHARS
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in transcript.splitlines(keepends=True):
        while len(line) > limit:
            cut = line.rfind(". ", 0, limit)
            cut = cut + 1 if cut > 0 else limit
            if current:
                chunks.append("".join(current))
                current, size = [], 0
            chunks.append(line[:cut])
            line = line[cut:]
        if size + len(line) > limit and current:
            chunks.append("".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line)
    if current:
        chunks.append("".join(current))
    return [chunk for chunk in chunks if chunk.strip()]


def group_notes(notes: list[str], limit: int | None = None) -> list[list[str]]:
    """Consecutive notes, grouped so that each group fits one window."""
    limit = limit or CHUNK_CHARS
    groups: list[list[str]] = []
    current: list[str] = []
    size = 0
    for note in notes:
        if current and size + len(note) > limit:
            groups.append(current)
            current, size = [], 0
        current.append(note)
        size += len(note)
    if current:
        groups.append(current)
    return groups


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


class MeetingPath:
    """One transcript on its way to a page; the pipeline lends its model client."""

    def __init__(self, pipeline: Pipeline):
        self.pipeline = pipeline

    def process(self, raw_text: str, now: datetime | None = None) -> dict:
        """Condense a meeting transcript into a wiki draft. Creates nothing.

        The one pipeline whose result is a *proposal*: the draft goes back into
        the chat, the user edits it there and accepts it (services/meeting.py).
        Nothing is written to the wiki behind their back, because a transcript
        is long enough that nobody would notice what a model got wrong.

        A transcript that fits one context window goes in as one piece: the
        thread running through a meeting is what the prompt is there to
        preserve, and one call sees all of it. Only when it does not fit — an
        hour of talking plus a screen reading every minute is several hundred
        thousand characters — does the meeting get summarized part by part and
        the parts merged afterwards (see _page_in_parts). Nothing is left out
        either way; the long path only takes more calls.
        """
        now = now or datetime.now()
        window = meeting_window()
        if fits_one_window(raw_text, window):
            try:
                text = self._page_in_one_call(raw_text, now)
            except AnswerCut:
                # The estimate was too kind for this text: a retry would be cut
                # the same way, parts are not.
                logging.getLogger(__name__).warning("meeting page cut at the window — written in parts")
                text = self._page_in_parts(raw_text, now, window)
        else:
            text = self._page_in_parts(raw_text, now, window)
        if not (text or "").strip():
            # An empty page is never saved (meeting.accept), so the meeting would
            # end without a word; the capture fails instead and can be retried.
            raise EmptyAnswer(f"the meeting model ({_quality_model()}) returned no text")
        title, body = split_title(text, now)
        meta = self._meeting_meta(title, body)
        return {
            "meeting": {
                "title": title,
                "text": body,
                "category": meta.category or "",
                "tags": meta.tags,
            }
        }

    def _page_in_one_call(self, transcript: str, now: datetime) -> str:
        """The whole transcript in one prompt — the short path, unchanged."""
        user = self._meeting_user(now) + f"Transcript:\n{transcript}"
        # Streamed like the other free-text generations, so a summary that takes
        # a minute is visibly being written rather than apparently hung.
        return self.pipeline.client.generate(
            "meeting_notes",
            prompts.load("meeting_notes"),
            user,
            _quality_model(),
            on_token=self.pipeline.on_token,
        ).strip()

    def _page_in_parts(self, transcript: str, now: datetime, window: int = MAX_NUM_CTX) -> str:
        """Map-reduce: notes per part, then one page from the notes.

        The map step keeps every piece of substance of its part and knows
        nothing about the page's shape; the reduce step is the meeting prompt
        plus the instruction that it is merging notes instead of reading a
        transcript. Nothing is dropped on the way — a number in part 7's notes
        is in the page because merge never throws anything away, only joins
        what belongs together.
        """
        parts = split_for_summary(transcript)
        notes = [
            self._notes_of_part(part, index, len(parts), now)
            for index, part in enumerate(parts, start=1)
        ]
        return self._merge_notes(notes, len(parts), now, round_=1, window=window)

    def _notes_of_part(self, part: str, index: int, count: int, now: datetime) -> str:
        """One part's notes. Not streamed: it is not the answer anybody reads."""
        user = (
            f"{self._meeting_user(now)}This is part {index} of {count} of the transcript:\n\n{part}"
        )
        return self.pipeline.client.generate(
            "meeting_part",
            prompts.load("meeting_part"),
            user,
            _quality_model(),
        ).strip()

    def _merge_notes(
        self, notes: list[str], count: int, now: datetime, round_: int, window: int = MAX_NUM_CTX
    ) -> str:
        """The page, from the notes — in batches when the notes need it too."""
        user = (
            f"{self._meeting_user(now)}The meeting was recorded in {count} parts. "
            f"These are the notes of {'all of them' if len(notes) == count else f'{len(notes)} of them'}, "
            f"in the order they were recorded:\n\n"
            + "\n\n".join(
                f"### Part {index}\n{note}" for index, note in enumerate(notes, start=1)
            )
        )
        if fits_one_window(user, window) or len(notes) == 1 or round_ > MAX_MERGE_ROUNDS:
            return self.pipeline.client.generate(
                "meeting_merge",
                prompts.load("meeting_notes") + MERGE_RULE,
                user,
                _quality_model(),
                on_token=self.pipeline.on_token,
            ).strip()
        # More notes than one window holds: merge them in batches, then merge
        # the merged ones. Only a very long meeting gets here at all.
        merged = [
            self.pipeline.client.generate(
                "meeting_merge",
                prompts.load("meeting_notes") + MERGE_RULE,
                f"{self._meeting_user(now)}Notes of consecutive parts of one meeting:\n\n"
                + "\n\n".join(batch),
                _quality_model(),
            ).strip()
            for batch in group_notes(notes, CHUNK_CHARS)
        ]
        return self._merge_notes(merged, count, now, round_ + 1, window)

    @staticmethod
    def _meeting_user(now: datetime) -> str:
        return f"Recording date: {prompts.format_date(now)}, time {now.strftime('%H:%M')}.\n\n"

    def _meeting_meta(self, title: str, body: str):
        """Which category and tags the page belongs to — a small second call.

        Never fatal: a page that arrives without metadata is still worth having,
        and services/taxonomy.py then derives the tags from its sections.
        """
        user = f"{_category_line()}Title: {title}\n\nPage:\n{body}"
        schema = meeting_meta_schema(taxonomy.categories())
        try:
            return self.pipeline.client.structured(
                "meeting_meta", prompts.load("meeting_meta"), user, schema, _model()
            )
        except Exception:  # noqa: BLE001 — the page is what matters, not its labels
            logging.getLogger(__name__).warning("meeting metadata failed", exc_info=True)
            return MeetingMeta(category=None, tags=[])
