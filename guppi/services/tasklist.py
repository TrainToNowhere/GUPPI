"""The open tasks, asked for in the chat, and the prompt that carries them out.

Both are lookups, not generations, so both run without a model (lesson learned
#2: the app fetches the data, the model never invents it): "what is still open"
is answered exactly, instantly, and with Ollama switched off.

The second half is why this module exists at all. A list read in the chat is
read once; the same list as a **prompt** leaves the app — pasted into whichever
model the user plans with. So the prompt carries everything a model needs to
work on the tasks without asking back: title, due date with its weekday (models
get weekdays wrong), priority, category, tags and notes, numbered so a model can
answer "task 3" and the user knows which one that is.

Asking for a *single* task is the same query narrowed by a topic: "offene
aufgaben zu stadtwerke" lists the open tasks that mention it. The trigger is
deliberately narrow — a capture like "aufgabe: Angebot kalkulieren" is a new
task and must stay one, so only a phrase that asks for the list counts, and only
when the sentence opens with it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from guppi.db.models import Item, ItemType
from guppi.i18n import t
from guppi.llm import prompts
from guppi.services import items as items_service

# A question about the list, in the shapes it actually gets asked in.
_LIST = re.compile(
    r"""
    \b(?:
        (?:alle|meine|sämtliche|die)\s+(?:noch\s+)?offenen?\s+aufgaben
      | welche\s+(?:noch\s+)?(?:offenen?\s+)?aufgaben
      | meine\s+(?:noch\s+)?aufgaben
      | offene[nr]?\s+aufgaben
      | aufgaben(?:liste|übersicht|stand)
      | todo(?:s|-?liste)?
      | offene\s+punkte
      | was\s+(?:ist|steht)\s+(?:noch\s+)?(?:offen|an)
      | was\s+muss\s+ich\s+(?:noch\s+)?(?:tun|machen|erledigen)
      | (?:all|my|open|which)\s+(?:open\s+)?tasks
      | task\s+list
      | what(?:'s|\s+is)\s+(?:still\s+)?(?:open|left|due)
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

# A sentence that opens like this is asking; one that opens with anything else
# only happens to contain the words ("Notiz: in der Besprechung ging es um
# offene Aufgaben") and must stay what it is.
_OPENER = re.compile(
    r"^(?:zeig|zeige|liste|list|gib|nenne|nenn|show|give|was|welche[rns]?|which|what|how)\b",
    re.IGNORECASE,
)

# "Erstelle aus allen offenen Aufgaben zu X einen Prompt" asks for the same
# list, as the prompt it ends in. The verb opens the sentence, so it only counts
# when the sentence also names the prompt — "erstelle eine Aufgabe: …" stays a
# new task.
_PROMPT_OPENER = re.compile(
    r"^(?:erstell|erzeug|schreib|generier|bau|mach|formulier|create|write|generate|build|make)\w*\b",
    re.IGNORECASE,
)
_PROMPT = re.compile(r"\bprompts?\b", re.IGNORECASE)
# A prompt request says what the prompt is for, and that takes words.
MAX_PROMPT_WORDS = 40

# "alle aufgaben auf erledigt setzen" is a command, not a question. Anything
# that wants the list *changed* goes through the ordinary pipeline.
_COMMAND = re.compile(
    r"\b(?:erledig|abhak|abschließ|abschliess|lösch|loesch|archivier|verschieb|"
    r"umbenenn|priorisier|streich|setz(?:e)?\s+(?:auf|alle)|markier|complete|"
    r"delete|archive|rename|reschedul)",
    re.IGNORECASE,
)

# A question that names a span ("What is due this week?", "Aufgaben für
# morgen") asks for part of the list. The lookup knows no period and answered
# with all of it, December included (found 2026-11-25); the Ask path reads the
# period, so the question goes there (journal E80).
_SPAN = re.compile(
    r"""
    \b(?:
        heute|morgen|übermorgen|uebermorgen|gestern
      | (?:diese[nrs]?|nächste[nrs]?|naechste[nrs]?|kommende[nrs]?|letzte[nrs]?)\s+(?:woche|monat|jahr|wochenende)
      | (?:am|bis|ab|für|fuer|zum)\s+(?:wochenende|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|monatsende|jahresende)
      | (?:am|bis)\s+\d{1,2}\.
      | montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag
      | today|tonight|tomorrow|yesterday
      | (?:this|next|last|coming)\s+(?:week|month|year|weekend)
      | (?:on|by|until|for)\s+(?:the\s+)?(?:weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)
      | monday|tuesday|wednesday|thursday|friday|saturday|sunday
    )\b
    # A day joined to a name is the name: "monday.com", "Montag-Sync".
    (?![.\-]\w)
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Long input is not a question about the list — it is a capture that mentions
# one (a note, a dictated thought, a meeting transcript).
MAX_WORDS = 14

# Notes are context, not the task; a wiki-sized note would push the tasks out of
# a small model's window and out of the prompt's usefulness.
NOTES_LIMIT = 400


@dataclass(frozen=True)
class Request:
    """A question about the open tasks, possibly narrowed to a topic."""

    needle: str = ""


def parse_request(text: str) -> Request | None:
    """The request in this input, or None if it is not one."""
    cleaned = " ".join(text.split())
    wants_prompt = bool(_PROMPT.search(cleaned)) and bool(_PROMPT_OPENER.match(cleaned))
    limit = MAX_PROMPT_WORDS if wants_prompt else MAX_WORDS
    if not cleaned or len(cleaned.split()) > limit:
        return None
    if _COMMAND.search(cleaned) or _SPAN.search(cleaned):
        return None
    trigger = _LIST.search(cleaned)
    if trigger is None:
        return None
    head = cleaned[: trigger.start()].strip(" ,.;:-–—")
    if head and not (_OPENER.match(head) or wants_prompt):
        return None
    return Request(needle=_topic(cleaned))


def _topic(text: str) -> str:
    # One rule for the subject of a question, shared with the request the ask
    # mode runs: "zum Thema X einen Prompt …" is about X, not about the rest.
    from guppi.services.query import topic_from_text

    return topic_from_text(text)


def open_tasks(now: datetime | None = None) -> list[Item]:
    """Open tasks — undone and unarchived — due first.

    `list_active` already orders them that way: overdue and soonest at the top,
    the undated ones last. It keeps an entry ticked off in the last 24 hours in
    the list on purpose (the hide rule is about what still demands attention),
    which is exactly what is *not* open any more — so done is filtered here.

    A snoozed task counts: "Später" on a reminder postpones the reminder, not
    the task. The task list shows it, so a question about the open tasks has to
    as well — leaving it out answered "nothing open on MindUnload" while twelve
    tasks sat in the list.
    """
    now = now or datetime.now()
    return [item for item in items_service.list_active(ItemType.TASK, now) if not item.done]


def summary(request: Request, now: datetime | None = None) -> dict:
    """The chat message for a request: the list, and the prompt made of it.

    Shaped like every other capture summary, so the chat renders it with
    everything else — it simply carries no created or applied entries, because
    asking a question changes nothing.
    """
    now = now or datetime.now()
    everything = open_tasks(now=now)
    # matches() is true for an empty needle, so the unfiltered case needs no
    # branch of its own.
    items = [item for item in everything if _about(item, request.needle)]
    return {
        "created": [],
        "links_created": 0,
        "applied": [],
        "unresolved": [],
        "tasks": {
            "as_of": now.isoformat(),
            "needle": request.needle,
            "shown": len(items),
            "total": len(everything),
            "items": [_snapshot(item) for item in items],
            # Only when there is something to hand over: a prompt over an empty
            # list asks a model to plan nothing.
            "prompt": as_prompt(items, now) if items else "",
        },
    }


def _about(item: Item, needle: str) -> bool:
    """Does a task belong to the topic? Title, notes, category or tags — the
    same rule as the request the ask mode runs, so "KI" is not "Kickoff"."""
    from guppi.services.query import word_pattern

    if not needle.strip():
        return True
    pattern = word_pattern(needle)
    return any(
        pattern.search(text)
        for text in (item.title, item.notes or "", item.category or "", " ".join(item.tags or []))
    )


def _snapshot(item: Item) -> dict:
    """What the chat draws, frozen at the moment of asking.

    Stored rather than re-read: the transcript is a record of what was answered,
    and re-rendering it from today's database would quietly rewrite history the
    moment a task is ticked off or deleted.
    """
    return {
        "id": item.id,
        "title": item.title,
        "due_at": item.due_at.isoformat() if item.due_at else None,
        "priority": item.priority.value if item.priority is not None else None,
        "category": item.category,
        "tags": list(item.tags),
    }


# --- the prompt -------------------------------------------------------------


def as_prompt(items: list[Item], now: datetime) -> str:
    """The open tasks as a prompt another model can work from.

    English data labels and ISO dates, the way every other piece of data handed
    to a model in this app is written (services/agenda.py): a date in the user's
    local style is exactly the format a model misreads.
    """
    head = f"# {t('tasks.prompt.title')}\n\n{t('tasks.prompt.as_of', when=_stamp(now))}\n\n"
    body = "\n".join(_prompt_line(index, item) for index, item in enumerate(items, 1))
    return f"{head}{body}\n\n{t('tasks.prompt.instruction')}\n"


def _prompt_line(index: int, item: Item) -> str:
    parts = [_due_part(item)]
    if item.priority is not None:
        parts.append(f"priority {item.priority.value}")
    if item.category:
        parts.append(f"category {item.category}")
    if item.tags:
        parts.append("tags " + ", ".join(item.tags))
    line = f"{index}. **{prompts.external_title(item, item.title)}** — " + " · ".join(parts)
    notes = " ".join((item.notes or "").split())
    if notes:
        line += f"\n   {t('tasks.prompt.notes')}: {prompts.external_notes(item, _shorten(notes))}"
    return line


def _due_part(item: Item) -> str:
    if item.due_at is None:
        return t("tasks.prompt.no_due")
    part = f"due {prompts.format_date(item.due_at)}"
    if item.due_at.strftime("%H:%M") != "00:00":
        part += f" {item.due_at.strftime('%H:%M')}"
    return part


def _shorten(notes: str) -> str:
    return notes if len(notes) <= NOTES_LIMIT else notes[: NOTES_LIMIT - 1].rstrip() + "…"


def _stamp(now: datetime) -> str:
    return now.strftime("%d.%m.%Y %H:%M")


def count_line(tasks: dict) -> str:
    """How many tasks the answer lists, and out of how many.

    Suppressed when nothing was filtered out: "7 von 7" is noise, and a count
    line that is always there stops being read.
    """
    shown, total = tasks.get("shown", 0), tasks.get("total", 0)
    if not shown:
        return ""
    if shown == total:
        return t("tasks.count.all", n=total)
    return t("tasks.count.filtered", shown=shown, total=total)


def empty_line(tasks: dict) -> str:
    """What to say when the list came back empty — with or without a topic."""
    needle = tasks.get("needle") or ""
    if needle:
        return t("tasks.empty.topic", needle=needle)
    return t("tasks.empty")
