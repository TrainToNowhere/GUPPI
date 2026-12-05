"""Two GUPPIs share one mailbox: the desktop and the phone app (E169) are the same program now.

The other mail sync tests check the format against the Android app MindUnload. Here both ends are this code, each
with its own database, and the mailbox is a list: what one sends, the other fetches.
"""

from __future__ import annotations

import pytest

from guppi.db import engine as db_engine
from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import items as items_service
from guppi.services import mail_sync, settings

from test_mail_sync import configure


class Mailbox:
    def __init__(self):
        self.mails: dict[str, str] = {}
        self.next_uid = 1

    def send(self, _config, _subject, body):
        self.mails[str(self.next_uid)] = body
        self.next_uid += 1

    def fetch(self, _config, _since, limit=300):
        return [mail_sync.FetchedMail(uid, body) for uid, body in list(self.mails.items())[:limit]]

    def delete(self, _config, uids):
        for uid in uids:
            self.mails.pop(uid, None)


@pytest.fixture
def two(tmp_path, monkeypatch):
    box = Mailbox()
    monkeypatch.setattr(mail_sync, "smtp_send", box.send)
    monkeypatch.setattr(mail_sync, "imap_fetch", box.fetch)
    monkeypatch.setattr(mail_sync, "imap_delete", box.delete)

    def use(name):
        db_engine.init_db(f"sqlite:///{tmp_path}/{name}.db")

    for name in ("desktop", "phone"):
        use(name)
        configure()
        assert mail_sync.run().error == ""  # the first run takes the backlog as sent
    return use


def _sync(use, name):
    use(name)
    report = mail_sync.run()
    assert report.error == ""
    return report


def _by_title(title):
    with session() as s:
        return s.query(Item).filter(Item.title == title).one_or_none()


def test_an_entry_made_on_the_desktop_arrives_on_the_phone(two):
    two("desktop")
    made = items_service.create(ItemType.TASK, "Milch kaufen", notes="3 Liter", tags=["laden"])

    assert _sync(two, "desktop").sent == 1
    assert _sync(two, "phone").received == 1
    arrived = _by_title("Milch kaufen")
    assert (arrived.sync_id, arrived.notes, arrived.tags) == (made.sync_id, "3 Liter", ["laden"])


def test_a_change_on_the_phone_goes_back_and_does_not_echo(two):
    two("desktop")
    items_service.create(ItemType.TASK, "Milch kaufen")
    _sync(two, "desktop")
    _sync(two, "phone")

    phone_item = _by_title("Milch kaufen")
    items_service.update(phone_item.id, title="Hafermilch kaufen")
    items_service.set_done(phone_item.id, True)
    assert _sync(two, "phone").sent == 1

    assert _sync(two, "desktop").received == 1
    back = _by_title("Hafermilch kaufen")
    assert back is not None and back.done

    # Neither side sends the change again.
    assert _sync(two, "desktop").sent == 0
    assert _sync(two, "phone").sent == 0


def test_an_archived_entry_is_archived_on_the_other_side(two):
    two("phone")
    made = items_service.create(ItemType.IDEA, "Balkon bepflanzen")
    _sync(two, "phone")
    _sync(two, "desktop")

    desktop_item = _by_title("Balkon bepflanzen")
    items_service.archive(desktop_item.id)
    _sync(two, "desktop")
    _sync(two, "phone")

    assert items_service.get(made.id).archived_at is not None


def _own_mail(days_old: float) -> str:
    from datetime import datetime, timedelta
    import json

    sent = datetime.now() - timedelta(days=days_old)
    event = {"v": 1, "kind": "bundle", "eventId": f"own-{days_old}", "instance": mail_sync.config().instance_id,
             "createdAt": int(sent.timestamp() * 1000), "captures": [], "items": []}
    return mail_sync.encrypt("correct horse battery staple", json.dumps(event))


@pytest.mark.parametrize(("days_old", "deleted"), [(0, False), (29, False), (31, True)])
def test_an_own_mail_stays_for_the_others_until_a_scan_no_longer_looks_back_that_far(
    monkeypatch, days_old, deleted
):
    configure()
    body = _own_mail(days_old)
    removed: list[str] = []
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [mail_sync.FetchedMail("7", body)])
    monkeypatch.setattr(mail_sync, "imap_delete", lambda c, uids: removed.extend(uids))

    assert mail_sync.pull_new() == 0
    assert removed == (["7"] if deleted else [])


def test_a_date_moved_on_the_phone_arrives_on_the_desktop(two):
    """#1613: "Datum etc wird nicht übernommen" — the plain path holds; the reported case is still unknown."""
    from datetime import datetime, timedelta

    two("desktop")
    items_service.create(ItemType.TASK, "Zahnarzt anrufen", due_at=datetime.now().replace(microsecond=0) + timedelta(days=2))
    _sync(two, "desktop")
    _sync(two, "phone")
    phone_item = _by_title("Zahnarzt anrufen")
    new_due = phone_item.due_at + timedelta(days=3, hours=2)
    items_service.update(phone_item.id, due_at=new_due)
    assert _sync(two, "phone").sent == 1
    assert _sync(two, "desktop").received == 1
    assert _by_title("Zahnarzt anrufen").due_at == new_due


def _chat_summary(capture_sync_id: str) -> dict:
    from guppi.db.models import Capture, ChatMessage

    with session() as s:
        capture = s.query(Capture).filter(Capture.sync_id == capture_sync_id).one()
        return s.query(ChatMessage).filter(ChatMessage.capture_id == capture.id).one().summary_json


def test_the_chat_bubble_on_the_other_device_links_its_own_entry(two):
    """Task 1638: "aus dem chat heraus kommt man nicht auf die synchronisierten einträge" — the bubble kept the
    sender's id (phone 1621 for desktop 1613)."""
    from test_mail_sync import finished_capture

    two("phone")
    for n in range(3):  # the phone's ids run ahead of the desktop's
        items_service.create(ItemType.IDEA, f"Füller {n}")
    _, capture_sync_id = finished_capture()
    with session() as s:
        made = s.query(Item).filter(Item.title == "Angebot").one()
        from guppi.db.models import ChatMessage, Capture
        capture = s.query(Capture).filter(Capture.sync_id == capture_sync_id).one()
        message = s.query(ChatMessage).filter(ChatMessage.capture_id == capture.id).one()
        message.summary_json = {"created": [{"id": made.id, "type": "TASK", "title": "Angebot"}]}
    _sync(two, "phone")
    _sync(two, "desktop")

    local = _by_title("Angebot")
    assert _chat_summary(capture_sync_id)["created"][0]["id"] == local.id


def test_a_turn_imported_before_the_fix_is_relinked(two):
    from guppi.db.models import Capture, ChatMessage

    two("desktop")
    with session() as s:
        capture = Capture(raw_text="Aufgabe Angebot", status=mail_sync.CaptureStatus.DONE, sync_id="old-turn",
                          sync_items_imported=True)
        s.add(capture)
        s.flush()
        s.add(Item(type=ItemType.TASK, title="Angebot", source_capture_id=capture.id))
        s.add(Item(type=ItemType.TASK, title="Etwas anderes"))
        s.flush()
        stranger = s.query(Item).filter(Item.title == "Etwas anderes").one().id
        s.add(ChatMessage(capture_id=capture.id,
                          summary_json={"created": [{"id": stranger, "type": "TASK", "title": "Angebot"}]}))

    assert mail_sync.relink_imported_turns() == 1

    assert _chat_summary("old-turn")["created"][0]["id"] == _by_title("Angebot").id
    assert mail_sync.relink_imported_turns() == 0


def test_a_failing_relink_does_not_stop_the_start(monkeypatch, caplog):
    from guppi import bootstrap

    monkeypatch.setattr(mail_sync, "relink_imported_turns", lambda: (_ for _ in ()).throw(RuntimeError("kaputt")))

    bootstrap._relink_imported_turns()

    assert "relinking imported chat turns failed" in caplog.text


LONG_NOTE = "Wir haben im Projekt über das Budget gesprochen. " * 20


def _summarise(item_id: int, text: str) -> None:
    from datetime import datetime

    from guppi.services import summaries

    with session() as s:
        row = s.get(Item, item_id)
        row.summary, row.summary_hash, row.summary_at = text, summaries._hash(row), datetime.now()


def test_a_summary_travels_with_its_note_and_does_not_echo(two):
    """The user, 2026-12-04: summaries go along with the mail sync (the desktop writes the backlog)."""
    from guppi.services import summaries

    two("desktop")
    note = items_service.create(ItemType.NOTE, "Projekt Budget", notes=LONG_NOTE)
    _sync(two, "desktop")
    _sync(two, "phone")
    two("desktop")
    _summarise(note.id, "Das Budget bleibt bei 40k.")
    assert _sync(two, "desktop").sent == 1

    _sync(two, "phone")

    arrived = _by_title("Projekt Budget")
    assert arrived.summary == "Das Budget bleibt bei 40k."
    assert arrived.id not in {item.id for item in summaries.pending()}
    assert _sync(two, "phone").sent == 0


def test_a_summary_of_an_older_text_does_not_travel(two):
    from guppi.services import summaries

    two("desktop")
    note = items_service.create(ItemType.NOTE, "Projekt Budget", notes=LONG_NOTE)
    _summarise(note.id, "Das Budget bleibt bei 40k.")
    items_service.update(note.id, notes=LONG_NOTE + " Neu: 50k.")
    _sync(two, "desktop")

    _sync(two, "phone")

    arrived = _by_title("Projekt Budget")
    assert arrived.summary is None
    assert arrived.id in {item.id for item in summaries.pending()}


def test_a_note_that_arrives_without_its_summary_is_not_summarised_again(two):
    """The user, 2026-12-04: "keine doppelte zusammenfassung" — the device the note was written on summarises it, and
    its summary follows with the next sync; the receiver does not pay for a second one."""
    from datetime import datetime

    from guppi.services import summaries

    class Client:
        def structured(self, *args):
            pytest.fail("the receiver summarised the note again")

    two("desktop")
    items_service.create(ItemType.NOTE, "Projekt Budget", notes=LONG_NOTE)
    _sync(two, "desktop")  # sent before the desktop got to its summary

    _sync(two, "phone")

    assert summaries.write_one(Client(), "m", backlog=False) is None
    assert _by_title("Projekt Budget").id in {item.id for item in summaries.pending()}  # the backlog still has it


def test_a_note_changed_here_is_still_summarised_at_once(two):
    from guppi.services import summaries

    class Client:
        def structured(self, *args):
            from guppi.services.summaries import NoteSummary

            return NoteSummary(summary="Budget 40k.")

    two("desktop")
    items_service.create(ItemType.NOTE, "Projekt Budget", notes=LONG_NOTE)
    _sync(two, "desktop")
    _sync(two, "phone")
    arrived = _by_title("Projekt Budget")
    items_service.update(arrived.id, notes=LONG_NOTE + " Neu: 50k.")

    assert summaries.write_one(Client(), "m", backlog=False) == arrived.id


def test_an_imported_task_leaves_the_summaries_alone(two):
    """Review of 1636: only a note that would get a summary is stamped — a stamp on every imported task moved the
    backlog's quarter-hour gap at every sync."""
    from guppi.services import summaries

    two("desktop")
    items_service.create(ItemType.TASK, "Milch kaufen")
    _sync(two, "desktop")

    _sync(two, "phone")

    assert _by_title("Milch kaufen").summary_at is None
    assert summaries._last_written() is None
