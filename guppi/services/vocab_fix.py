"""The user's own words as a correction after whisper — for the NPU, which takes no hints (E75).

On the CPU, faster-whisper takes the vocabulary of the user's open entries as hotwords (E58: 33 % → 8 % word errors
on names and loanwords). On the NPU hotwords fail (fixed shapes), and whisper writes "Miller" for Müller, "Relunge"
for Relaunch. So the same vocabulary is applied afterwards, by a rule, no model:

    a transcript word of six letters or more that is NOT a real German word is replaced by the one word of the
    vocabulary that has the same Kölner Phonetik code (a German sound code), differs in length by at most one letter,
    and is at least half alike as a string. Two candidates, or none: the word stays.

Measured (E75; speech by Piper, whisper large-v3-turbo on the NPU): known words 35 % → 29 % word errors on the
development sentences, 7 % → 0 % on held-out ones; sentences about other things unchanged, also the traps
("Bäckerei", "Flüge", "Medien"). The guard against real words is what makes it safe: without it, 154 of 211 250 words
of the user's real entries changed — 85 of them "Fehler" → "Flyer", which sound alike; with it, 4 (and 0 of 17 241
words of mirrored calendar and Jira entries). It costs a fix of "Bäcker" → "Becker" (both real words): a rule cannot
know which baker was meant.

The real words come from the system's German word list (`wngerman`, /usr/share/dict/ngerman). Without it there is no
correction at all — the rule without its guard does harm.
"""

from __future__ import annotations

import difflib
import re

WORD = re.compile(r"[\wäöüÄÖÜß-]+")
WORD_LIST = "/usr/share/dict/ngerman"
MIN_LETTERS = 6
SALUTATIONS = frozenset({"herr", "herrn", "frau", "dr", "prof"})

_dictionary: set[str] | None = None


def koeln(word: str) -> str:
    """Kölner Phonetik: German words that sound alike get the same digits ("Miller", "Müller" → 657)."""
    w = word.lower().replace("ß", "s")
    codes = []
    for i, ch in enumerate(w):
        prev = w[i - 1] if i else ""
        nxt = w[i + 1] if i + 1 < len(w) else ""
        if ch in "aeijouyäöü":
            code = "0"
        elif ch == "b":
            code = "1"
        elif ch == "p":
            code = "3" if nxt == "h" else "1"
        elif ch in "dt":
            code = "8" if nxt in "csz" else "2"
        elif ch in "fvw":
            code = "3"
        elif ch in "gkq":
            code = "4"
        elif ch == "c":
            if i == 0:
                code = "4" if nxt in "ahkloqrux" else "8"
            else:
                code = "4" if nxt in "ahkoqux" and prev not in "sz" else "8"
        elif ch == "x":
            code = "8" if prev in "ckq" else "48"
        elif ch == "l":
            code = "5"
        elif ch in "mn":
            code = "6"
        elif ch == "r":
            code = "7"
        elif ch in "sz":
            code = "8"
        else:  # h, and anything that is not a letter
            code = ""
        codes.append(code)
    raw = "".join(codes)
    collapsed = "".join(c for i, c in enumerate(raw) if i == 0 or c != raw[i - 1])
    return collapsed[:1] + collapsed[1:].replace("0", "") if collapsed else ""


def dictionary() -> set[str]:
    """Real German words, casefolded; empty when the word list is not installed."""
    global _dictionary
    if _dictionary is None:
        try:
            with open(WORD_LIST, encoding="utf-8") as handle:
                _dictionary = {line.strip().casefold() for line in handle if line.strip()}
        except OSError:
            _dictionary = set()
    return _dictionary


def vocabulary_of(hint: str | None) -> list[str]:
    """The words worth correcting towards, from the hotwords string voice.vocabulary() builds: the capitalised words
    of titles — names, firms, loanwords. Tags are plain lowercase words ("kunden"), salutations are everywhere."""
    words: list[str] = []
    seen: set[str] = set()
    for word in WORD.findall(hint or ""):
        key = word.casefold()
        if len(word) >= 4 and word[:1].isupper() and key not in SALUTATIONS and key not in seen:
            seen.add(key)
            words.append(word)
    return words


def fix(text: str, vocabulary: list[str]) -> str:
    """The text with misheard words turned into the user's own; unchanged without a word list."""
    real = dictionary()
    if not real or not vocabulary:
        return text
    known = {word.casefold() for word in vocabulary}
    codes = [(word, koeln(word)) for word in vocabulary]

    def replace(match):
        heard = match.group(0)
        key = heard.casefold()
        if len(heard) < MIN_LETTERS or key in known or key in real:
            return heard
        code = koeln(heard)
        candidates = {
            word.casefold(): word for word, word_code in codes
            if word_code == code and abs(len(word) - len(heard)) <= 1
            and difflib.SequenceMatcher(None, word.casefold(), key).ratio() >= 0.5
        }
        return next(iter(candidates.values())) if len(candidates) == 1 else heard

    return WORD.sub(replace, text)
