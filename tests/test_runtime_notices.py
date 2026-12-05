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


@pytest.mark.parametrize("module, method", [("ics_sync", "_maybe_sync_calendar"), ("atlassian_sync", "_maybe_sync_atlassian")])
def test_a_quiet_sync_failure_pushes_no_notice(monkeypatch, module, method):
    """A late network at login is no news (E127): only a reported failure reaches the page."""
    import asyncio

    from guppi.services import atlassian_sync, ics_sync

    sync = {"ics_sync": ics_sync, "atlassian_sync": atlassian_sync}[module]
    monkeypatch.setattr(sync, "is_due", lambda now=None: True)
    loop = runtime.Runtime(client=None)

    monkeypatch.setattr(sync, "sync_configured", lambda now=None: sync.Report(error="down", offline=True, quiet=True))
    asyncio.run(getattr(loop, method)())
    assert list(loop.events.events) == []

    monkeypatch.setattr(sync, "sync_configured", lambda now=None: sync.Report(error="down", offline=True, quiet=False))
    asyncio.run(getattr(loop, method)())
    assert [event["kind"] for event in loop.events.events] == ["error"]


def test_a_quiet_mail_sync_failure_pushes_no_notice(monkeypatch):
    """04.12.: the chat sync met the late network too — quiet like the calendar."""
    import asyncio

    from guppi.services import mail_sync

    monkeypatch.setattr(mail_sync, "is_due", lambda now=None: True)
    loop = runtime.Runtime(client=None)

    monkeypatch.setattr(mail_sync, "run", lambda now=None: mail_sync.SyncReport(error="down", quiet=True))
    asyncio.run(loop._maybe_sync_mail())
    assert list(loop.events.events) == []

    monkeypatch.setattr(mail_sync, "run", lambda now=None: mail_sync.SyncReport(error="down"))
    asyncio.run(loop._maybe_sync_mail())
    assert [event["kind"] for event in loop.events.events] == ["error"]


def test_the_index_is_built_in_the_background_without_holding_the_loop(monkeypatch, tmp_path):
    """E133: the first build takes minutes; reminders and syncs must not wait for it."""
    import asyncio

    from fake_embedder import FakeEmbedder

    from guppi.db.models import ItemType
    from guppi.services import embeddings, items as items_service, vector_index

    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    vector_index.forget()
    monkeypatch.setattr(embeddings, "get", lambda: FakeEmbedder())
    items_service.create(type=ItemType.NOTE, title="Notiz", notes="text")
    loop = runtime.Runtime(client=None)

    async def run():
        await loop._maybe_refresh_index()  # returns at once, the work runs on its own
        await loop._index_task
        await loop._maybe_refresh_index()
        await loop._index_task

    asyncio.run(run())
    assert vector_index.ready()
    vector_index.forget()


def test_without_numpy_the_loop_goes_on_without_an_index(monkeypatch, caplog):
    """The phone app has no numpy: every minute the index step raised, and the summaries after it never ran (#1634)."""
    import asyncio
    import sys

    import guppi.services

    for name in ('embeddings', 'vector_index'):
        # `from guppi.services import x` now raises ImportError, as on a machine without numpy
        monkeypatch.setitem(sys.modules, f"guppi.services.{name}", None)
        monkeypatch.delattr(guppi.services, name, raising=False)
    loop = runtime.Runtime(client=None)

    asyncio.run(loop._maybe_refresh_index())
    asyncio.run(loop._maybe_refresh_index())

    assert loop._index_task is None
    assert caplog.text.count("no vector index: numpy is missing") == 1  # said once, not every minute


def test_the_phone_summarises_only_its_new_notes(monkeypatch):
    """The user, 2026-12-04: on the phone through the API at once; the backlog stays the desktop's (mail sync)."""
    import asyncio

    from guppi import device
    from guppi.services import summaries

    calls = []
    monkeypatch.setattr(summaries, "write_one", lambda *args, **kwargs: calls.append(kwargs.get("backlog")))

    async def run(phone: bool) -> None:
        monkeypatch.setattr(device, "on_android", lambda: phone)
        loop = runtime.Runtime(client=None)
        await loop._maybe_summarize()
        await loop._summary_task

    asyncio.run(run(True))
    asyncio.run(run(False))

    assert calls == [False, True]


def test_without_the_model_no_index_task_starts(monkeypatch):
    import asyncio

    from guppi.services import embeddings

    monkeypatch.setattr(embeddings, "get", lambda: None)
    loop = runtime.Runtime(client=None)
    asyncio.run(loop._maybe_refresh_index())
    assert loop._index_task is None


def test_the_background_summarizes_a_long_note_without_holding_the_loop(monkeypatch):
    """Task 1536: one summary at a time, on its own task; the next turn waits for the rate (four an hour)."""
    import asyncio

    from conftest import FakeLlmClient

    from guppi import pipeline
    from guppi.db.models import ItemType
    from guppi.llm.schemas import NoteSummary
    from guppi.services import items as items_service

    monkeypatch.setattr(pipeline, "_model", lambda: "model")
    note = items_service.create(ItemType.NOTE, "Projekt", notes="Das Budget bleibt bei 40k. " * 40)
    client = FakeLlmClient({"note_summary": [NoteSummary(summary="Budget bleibt bei 40k.")]})
    loop = runtime.Runtime(client=client)

    async def run():
        await loop._maybe_summarize()  # returns at once
        await loop._summary_task
        await loop._maybe_summarize()  # within the hour's gap: no second call (FakeLlmClient would fail)
        await loop._summary_task

    asyncio.run(run())
    assert items_service.get(note.id).summary == "Budget bleibt bei 40k."


def test_a_refused_cloud_index_step_pauses_for_an_hour(monkeypatch, caplog):
    """Review of 1636: a wrong key answered 401 at every minute, each with a traceback (and paid batches redone)."""
    import asyncio
    from datetime import datetime, timedelta

    from guppi.llm.openrouter import OpenRouterError
    from guppi.services import embeddings, vector_index

    calls = []

    def refuse(limit=None, embedder=None):
        calls.append(1)
        raise OpenRouterError("HTTP 401: no auth")

    monkeypatch.setattr(embeddings, "get", lambda: object())
    monkeypatch.setattr(vector_index, "refresh", refuse)
    loop = runtime.Runtime(client=None)

    async def run():
        start = datetime.now()
        for later in (timedelta(0), timedelta(minutes=1), timedelta(hours=1, minutes=1)):
            await loop._maybe_refresh_index(now=start + later)
            if loop._index_task is not None:
                await loop._index_task

    asyncio.run(run())

    assert len(calls) == 2  # the first, then again only after the hour
    assert "Traceback" not in caplog.text and "vector index step refused" in caplog.text
