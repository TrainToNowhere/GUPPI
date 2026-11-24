"""When a capture is plainly something new — and the router need not be asked.

Every capture first asks a model what *kind* of input it is (new entries, a
change to existing ones, a question). On the user's real data that call was
6.7 s of a 22.6 s wait — 30 % — and in 66 of 66 captures its answer was "new
entries" (journal E53). This rule answers that one case without a model, and
only that one: it says "plainly new" or nothing. Anything that might change an
entry or ask about one still goes to the router, so a wrong "nothing" costs the
old 6.7 s, never a lost command.

What sends a sentence to the router:

* fewer than MIN_WORDS words — commands and questions are short, and no list
  of words knows every way of saying "done": "Druckfreigabe ist raus",
  "Bewerbung Klein durch", "Kostenvoranschlag ist da" all slipped through a
  first word-only version on sentences written after it (8 of 15 wrong);
* a question mark, or a sentence that opens like a question or a lookup
  ("was steht an", "zeig mir", "habe ich …");
* a word that reports something as done, gone or moved ("erledigt",
  "gekauft", "abgesagt", "kann weg", "verschieb", "lösch", "erst", "doch
  nicht", …) — those are what commands are made of;
* a target date after "auf" ("Zahnarzt auf Freitag") — a reschedule.

Measured (curious-agent/tools/route_rule.py): no command or question of 45
in two corpora is taken for new — the longest of them has 9 words, the
threshold keeps a margin of 3. On the user's real captures 23 of 66 (35 %)
skip the router: the long dictations, their main path. Named risk: a command
of 12 or more words without any of the words below would become an entry —
undo is one click away. False negatives cost the router call, nothing else.
"""

from __future__ import annotations

import re

# Shorter than this always asks the router (see above).
MIN_WORDS = 12

# How a question or a lookup opens. Whisper usually writes the "?", typing
# often leaves it out.
QUESTION_OPENERS = (
    "was ", "wann ", "wie ", "wo ", "wer ", "wen ", "wem ", "welche", "warum ", "wieso ", "weshalb ", "woran ",
    "wofür ", "womit ", "worüber ", "wieviel", "zeig", "liste ", "list ", "gib mir", "gibt es", "habe ich",
    "hab ich", "hatte ich", "bin ich", "steht ", "stehen ", "ist ", "sind ", "muss ich", "soll ich", "kannst du",
    "such ", "suche ", "finde ", "sag mir", "erzähl",
)

# Words a change to an existing entry is made of. Stems match a word's start.
COMMAND_STEMS = (
    "erledig", "abgehakt", "abhak", "gekauft", "bezahlt", "abgeholt", "gebucht", "geschafft", "abgeschlossen",
    "fertig", "abgesagt", "absag", "entfällt", "fällt", "gelöscht", "lösch", "entfern", "streich", "gestrichen",
    "verschieb", "verschoben", "verleg", "schieb", "umbenenn", "benenn", "umgenannt", "priorit", "wiederhol",
    "markier", "änder", "korrigier", "storn",
)
# Whole words (or pairs) that turn a sentence into a change.
COMMAND_WORDS = ("erst", "weg", "statt", "anstatt", "nicht mehr", "doch nicht", "hab ich", "habe ich")
# An imperative at the start that works on an existing entry ("mach das …",
# "setz die …", "trag … aus").
COMMAND_OPENERS = ("mach das", "mach die", "mach den", "setz", "trag ", "hak ", "schieb", "stell ")

DATE_WORDS = (
    "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag", "morgen", "übermorgen",
    "heute", "nächste", "kommende", "den", "januar", "februar", "märz", "april", "mai", "juni", "juli", "august",
    "september", "oktober", "november", "dezember",
)
_TARGET_DATE = re.compile(r"\bauf\s+(?:" + "|".join(DATE_WORDS) + r")\b|\bauf\s+\d")


def plainly_new(text: str) -> bool:
    """True when the sentence can only be something new to record."""
    said = " ".join((text or "").casefold().split())
    if len(said.split()) < MIN_WORDS or "?" in said:
        return False
    if said.startswith(QUESTION_OPENERS) or said.startswith(COMMAND_OPENERS):
        return False
    words = re.findall(r"\w+", said)
    if any(word.startswith(COMMAND_STEMS) for word in words):
        return False
    padded = f" {' '.join(words)} "
    if any(f" {phrase} " in padded for phrase in COMMAND_WORDS):
        return False
    return not _TARGET_DATE.search(said)
