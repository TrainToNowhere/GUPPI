"""The app's own FAQ as help in the Ask mode: "Wie lege ich eine Serie an?" is answered from it (E78).

No model picks the answers. A question is help when it asks how to do something or what something is ("wie kann
ich", "wo stelle ich", "was bedeutet", "how do I") — a question about the user's own entries ("was steht morgen an?",
"wo ist der Ersatzschlüssel?") is not, and gets no FAQ. The FAQ entries are then ranked by the words they share with
the question, in both languages, so a German question finds the answer while the interface is English; the words of
the question count three times, those of the answer once. Entries below the threshold stay out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from guppi import i18n
from guppi.i18n import t
from guppi.web.faq import FAQ_GROUPS

LIMIT = 3
THRESHOLD = 3
STEM = 5  # letters a word is compared by: "archiviere" and "archivieren", "Aufnahme" and "aufnehmen" stay apart

# How a question about the app begins. A question about one's own entries asks what, when or where something
# of the user's is — "wo ist", "was steht", "wann" — and does not match. The name "GUPPI" alone is no sign: the
# user's own entries are about a project of that name ("offene Aufgaben zu GUPPI").
ASKS_HOW = re.compile(
    r"\b(?:wie\s+(?:kann|könnte|mache|mach|lege|stelle|funktioniert|geht|nehme|finde|ändere|lösche|sehe|bekomme|"
    r"verschiebe|archiviere|benutze|nutze|richte|schalte|hänge|teile|exportiere|importiere|sichere|starte|"
    r"erfasse|plane|aktiviere|deaktiviere|lasse|kriege|füge)\b"
    r"|wo\s+(?:stelle|finde|schalte|ändere|sehe)\b"
    r"|was\s+(?:bedeutet|bedeuten|heißt|macht|machen|ist\s+(?:der|die|das)\s+\w+[-\s]?(?:modus|reiter|knopf|button|ansicht))\b"
    r"|warum\s+(?:sind|ist|wird|werden|kann|geht|fehlt|fehlen)\b"
    r"|kann\s+(?:ich|man|guppi|die\s+app|der\s+chat)\b"
    r"|geht\s+das\b"
    r"|how\s+(?:do|can|does|to)\b|where\s+(?:do|can|is\s+the)\b|what\s+(?:does|do)\b.*\bmean\b"
    r"|why\s+(?:is|are|does|do|can)\b|can\s+(?:i|guppi|the\s+app|the\s+chat)\b)",
    re.IGNORECASE,
)
WORD = re.compile(r"[\wäöüß/]+", re.IGNORECASE)
STOP = frozenset(
    """aber alle also auch dann dass dein deine denen dich diese dieser dieses doch eine einem einen einer eines
    etwas habe haben hier immer kann kein keine machen mein meine mich mit nach nicht noch oder ohne schon sehr sind
    soll über unter viel wenn werde werden wird wieder wann warum welche welcher wie wo was ich der die das und ist
    the and for with what when where which how does can this that your from into have about there them they their
    then than also only just other some more most been were will would could should""".split()
)


@dataclass(frozen=True)
class Entry:
    key: str
    question: str
    answer: str


def _stems(text: str) -> set[str]:
    return {
        word[:STEM]
        for word in (w.casefold() for w in WORD.findall(text or ""))
        if len(word) >= 3 and word not in STOP
    }


@lru_cache(maxsize=1)
def _index() -> tuple[tuple[str, frozenset[str], frozenset[str]], ...]:
    """Per FAQ entry: its key and the stems of its question and of its answer, in every language."""
    rows = []
    for group, questions in FAQ_GROUPS:
        for question in questions:
            key = f"{group}.{question}"
            asked, answered = set(), set()
            for texts in i18n.TRANSLATIONS.values():
                asked |= _stems(texts.get(f"faq.{key}.q", ""))
                answered |= _stems(texts.get(f"faq.{key}.a", ""))
            rows.append((key, frozenset(asked), frozenset(answered - asked)))
    return tuple(rows)


def asks_how(text: str) -> bool:
    """Is the question about the app — how to do something, what something means?"""
    return bool(ASKS_HOW.search(text or ""))


def relevant(text: str, limit: int = LIMIT) -> list[Entry]:
    """The FAQ entries that answer a question about the app, best first, in the interface's language."""
    if not asks_how(text):
        return []
    words = _stems(text)
    scored = []
    for key, asked, answered in _index():
        score = 3 * len(words & asked) + len(words & answered)
        if score >= THRESHOLD:
            scored.append((score, key))
    scored.sort(key=lambda row: -row[0])
    return [Entry(key, t(f"faq.{key}.q"), t(f"faq.{key}.a")) for _, key in scored[:limit]]


def block(entries: list[Entry]) -> str:
    """The section the answer model reads them from."""
    if not entries:
        return ""
    lines = ["GUPPI help (the app's own FAQ — for questions about how GUPPI works):"]
    for entry in entries:
        lines.append(f"Q: {entry.question}\nA: {entry.answer}")
    return "\n\n".join(lines) + "\n\n"
