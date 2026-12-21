"""A short summary of a long note, written in the background (task 1536).

The user, 2026-12-03: only long notes; at most four an hour, the background finds the notes without one by
itself; shown in the chat's found entries, the entry's head and the search; narrow (two sentences).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from conftest import FakeLlmClient
from sqlalchemy import func, select

from guppi.ask import found_entries
from guppi.db.engine import session
from guppi.db.models import CaptureMode, Item, ItemEvent, ItemType
from guppi.llm.schemas import NoteSummary
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import mail_sync
from guppi.services import summaries
from guppi.web.serializers import item as item_dict

LONG = "Wir haben im Projekt über das Budget gesprochen. " * 20  # about 1000 characters


def _client(*texts: str) -> FakeLlmClient:
    return FakeLlmClient({"note_summary": [NoteSummary(summary=text) for text in texts]})


def _long_note(title: str = "Projekt Budget") -> Item:
    return items_service.create(ItemType.NOTE, title, notes=LONG)


def test_only_a_long_unarchived_note_waits_for_a_summary():
    note = _long_note()
    items_service.create(ItemType.NOTE, "Kurz", notes="Nur ein Satz.")
    items_service.create(ItemType.TASK, "Lange Aufgabe", notes=LONG)
    old = _long_note("Alt")
    items_service.archive(old.id)

    assert [item.id for item in summaries.pending()] == [note.id]


def test_a_summary_is_written_narrow_and_shown_with_the_entry():
    note = _long_note()
    now = datetime.now()

    written = summaries.write_one(_client("Das Budget des Projekts. " * 30), "model", now)

    assert written == note.id
    item = items_service.get(note.id)
    assert len(item.summary) <= summaries.SUMMARY_CHARS
    assert item_dict(item)["summary"] == item.summary
    assert item_dict(item)["summary_stale"] is False


def test_writing_a_summary_is_no_change_to_the_entry():
    note = _long_note()
    before = items_service.get(note.id).updated_at
    with session() as s:
        events = s.scalar(select(func.count()).select_from(ItemEvent))

    summaries.write_one(_client("Budget bleibt bei 40k."), "model", datetime.now())

    assert items_service.get(note.id).updated_at == before
    with session() as s:
        assert s.scalar(select(func.count()).select_from(ItemEvent)) == events


def _age(item_id: int, days: int) -> None:
    """An older note: written before the summaries existed, the backlog."""
    with session() as s:
        row = s.get(Item, item_id)
        row.created_at = row.updated_at = datetime.now() - timedelta(days=days)


def test_the_backlog_gets_at_most_four_an_hour():
    _age(_long_note("A").id, 30)
    _age(_long_note("B").id, 30)
    now = datetime.now()
    assert summaries.write_one(_client("Eins."), "model", now) is not None

    assert summaries.write_one(_client("Zwei."), "model", now + timedelta(minutes=10)) is None
    assert summaries.write_one(_client("Zwei."), "model", now + timedelta(minutes=16)) is not None


def test_a_new_note_is_summarised_at_once_beside_the_backlog():
    """The user, 2026-12-04: "auf dem desktop sollte das auch ohne zeitverlust möglich sein"."""
    _age(_long_note("Alt").id, 30)
    now = datetime.now()
    summaries.write_one(_client("Alt."), "model", now)  # the backlog's turn for this quarter hour
    fresh = _long_note("Neu")

    assert summaries.write_one(_client("Neu."), "model", now + timedelta(minutes=1)) == fresh.id


def test_a_changed_note_is_summarised_again_at_once():
    note = _long_note()
    now = datetime.now()
    summaries.write_one(_client("Budget 40k."), "model", now)
    items_service.update(note.id, notes=LONG + " Neu: 50k.")

    assert summaries.write_one(_client("Budget 50k."), "model", now + timedelta(minutes=1)) == note.id


def test_a_new_note_whose_summary_failed_waits_for_the_backlog():
    """Not a retry every minute — on the phone each would be a paid cloud call."""
    note = _long_note()
    now = datetime.now()
    failing = FakeLlmClient({"note_summary": [RuntimeError("down"), NoteSummary(summary="Später.")]})
    summaries.write_one(failing, "model", now)

    assert summaries.write_one(failing, "model", now + timedelta(minutes=1)) is None
    assert summaries.write_one(failing, "model", now + timedelta(minutes=16)) == note.id


def test_a_new_note_waits_out_a_model_that_is_not_there_yet():
    """colibri still loading (four notes 04.12., morning and after a restart): no call was made, so none was paid
    for — the note stays fresh and is tried again the next minute, not hours later in the backlog."""
    from guppi.llm.openrouter import EngineUnreachable

    note = _long_note()
    now = datetime.now()
    loading = FakeLlmClient({"note_summary": [EngineUnreachable("colibri names no model yet"),
                                              NoteSummary(summary="Budget 40k.")]})

    assert summaries.write_one(loading, "model", now) is None
    assert items_service.get(note.id).summary_at is None
    assert summaries.write_one(loading, "model", now + timedelta(minutes=1)) == note.id


def test_without_the_backlog_only_new_notes_are_summarised():
    """The phone: its own new notes through the API at once; the old ones come summarised from the desktop."""
    _age(_long_note("Alt").id, 30)
    now = datetime.now()

    assert summaries.write_one(_client("Alt."), "model", now, backlog=False) is None
    fresh = _long_note("Neu")
    assert summaries.write_one(_client("Neu."), "model", now, backlog=False) == fresh.id


def test_none_while_a_capture_waits_for_the_model():
    _long_note()
    capture_service.enqueue("Milch kaufen", CaptureMode.CAPTURE)

    assert summaries.write_one(_client("Budget."), "model", datetime.now()) is None


def test_a_changed_note_keeps_its_old_summary_until_a_new_one_is_written():
    # The user, 2026-12-05: the summary stays readable after an edit, marked as written from the older text. Hiding it
    # left the note without one until the background caught up, on the desktop usually for hours.
    note = _long_note()
    now = datetime.now()
    summaries.write_one(_client("Budget bleibt bei 40k."), "model", now)

    items_service.update(note.id, notes=LONG + " Neu: das Budget steigt auf 50k.")

    served = item_dict(items_service.get(note.id))
    assert served["summary"] == "Budget bleibt bei 40k."
    assert served["summary_stale"] is True
    assert [item.id for item in summaries.pending()] == [note.id]
    summaries.write_one(_client("Budget steigt auf 50k."), "model", now + timedelta(minutes=16))
    served = item_dict(items_service.get(note.id))
    assert served["summary"] == "Budget steigt auf 50k."
    assert served["summary_stale"] is False


def test_only_a_fresh_summary_travels_with_the_mail():
    # A stale one would arrive on the phone as if it described the note (mail_sync._current_summary).
    note = _long_note()
    summaries.write_one(_client("Budget bleibt bei 40k."), "model", datetime.now())
    items_service.update(note.id, notes=LONG + " Neu: das Budget steigt auf 50k.")

    assert mail_sync._current_summary(items_service.get(note.id)) is None


def test_a_failed_summary_does_not_block_the_others():
    _age(_long_note("Erst").id, 30)
    _age(_long_note("Dann").id, 30)
    now = datetime.now()
    failing = FakeLlmClient({"note_summary": [RuntimeError("device lost"), NoteSummary(summary="Weiter.")]})
    failed, other = [item.id for item in summaries.pending()]

    assert summaries.write_one(failing, "model", now) is None
    assert summaries.write_one(failing, "model", now + timedelta(minutes=16)) == other

    assert items_service.get(failed).summary is None
    assert items_service.get(other).summary == "Weiter."


def test_the_found_entries_carry_their_summary():
    note = _long_note()
    summaries.write_one(_client("Budget bleibt bei 40k."), "model", datetime.now())

    found = found_entries([items_service.get(note.id)])

    assert found["entries"][0]["summary"] == "Budget bleibt bei 40k."


def test_a_long_summary_is_cut_at_a_sentence_or_a_word_never_inside_one():
    # 1 of the first 8 real summaries ended mid-word at 240 characters (2026-12-03).
    two = "Das Budget des Projekts bleibt bei vierzigtausend Euro. " * 3 + "Ein langer zweiter Satz " * 10
    assert summaries.narrow(two) == ("Das Budget des Projekts bleibt bei vierzigtausend Euro. " * 3).strip()
    one = "Wort " * 80
    cut = summaries.narrow(one)
    assert len(cut) <= summaries.SUMMARY_CHARS and cut.endswith("Wort …")
    assert summaries.narrow("  Kurz   und gut.  ") == "Kurz und gut."
    stored = ("Erster Satz. " + "lang " * 60)[: summaries.SUMMARY_CHARS]  # cut by length before narrow() existed
    assert summaries.narrow(stored) == "Erster Satz."


def test_the_found_entries_say_when_a_summary_is_older_than_the_note():
    # Wherever the summary is shown as what the note says, it says when it was written from another text (task 1671):
    # the entry head, the search, and the chat's found entries.
    note = _long_note()
    summaries.write_one(_client("Budget bleibt bei 40k."), "model", datetime.now())
    items_service.update(note.id, notes=LONG + " Neu: das Budget steigt auf 50k.")

    found = found_entries([items_service.get(note.id)])

    assert found["entries"][0]["summary"] == "Budget bleibt bei 40k."
    assert found["entries"][0]["summary_stale"] is True


def test_the_backlog_waits_quietly_while_colibri_sleeps(caplog):
    """#1733: asleep, colibri does not answer the backlog for hours. One line a minute about it would fill the log;
    the wait of a note the user just wrote is still worth its line."""
    import logging

    from guppi.llm.openrouter import EngineUnreachable

    _age(_long_note("Alt").id, 30)
    asleep = FakeLlmClient({"note_summary": [EngineUnreachable("colibri names no model yet")]})

    with caplog.at_level(logging.INFO, logger="guppi.services.summaries"):
        assert summaries.write_one(asleep, "model", datetime.now()) is None

    assert not [record for record in caplog.records if record.levelno >= logging.INFO]
