"""The in-app notices of the background loop are translated texts.

The loop pushes short notices into the browser's toast stack. They must come
from the i18n table (both languages), never as hard-coded English; only the
internal "capture done" signal, which the UI swallows, stays a literal.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from guppi import i18n
from guppi.services import housekeeping
from guppi.web import runtime

RUNTIME = Path(runtime.__file__)


def test_the_loop_pushes_no_hard_coded_text():
    source = RUNTIME.read_text(encoding="utf-8")
    literals = re.findall(r"events\.push\(\s*f?[\"']([^\"']*)", source)
    assert literals == ["capture done"]


@pytest.mark.parametrize(
    "key",
    [
        "sync.calendar.updated", "sync.calendar.failed",
        "sync.atlassian.updated", "sync.atlassian.failed",
        "sync.mail.synced", "sync.mail.failed",
        "backup.written", "media.removed.one", "media.removed.other",
    ],
)
def test_every_notice_exists_in_both_languages(key):
    for lang in ("en", "de"):
        assert i18n.TRANSLATIONS[lang].get(key), (lang, key)


@pytest.mark.parametrize(
    ("lang", "count", "text"),
    [("de", 1, "1 alte Mediendatei entfernt"), ("de", 3, "3 alte Mediendateien entfernt"),
     ("en", 1, "1 old media file removed"), ("en", 3, "3 old media files removed")],
)
def test_removed_media_notice_has_singular_and_plural(lang, count, text):
    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        assert housekeeping.removed_notice(count) == text
    finally:
        i18n.set_language(previous)
