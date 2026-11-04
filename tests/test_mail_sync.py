"""Encrypted mail sync: envelope, payload, outbox, inbox and compatibility.

The SMTP/IMAP calls are replaced in these tests — what is checked is the part
that is easy to get wrong and expensive to debug against a real mailbox: the
ciphertext (including its Android-compatible envelope), the stable ids that
make delivery idempotent, and the translation of an Android summary into what
the desktop bubble can render.
"""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from mindunload.db.engine import session
from mindunload.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    Item,
    ItemEvent,
    ItemType,
    Priority,
)
from mindunload.services import items as items_service
from mindunload.services import mail_sync
from mindunload.services import settings


def configure(**overrides) -> None:
    values = {
        "mail_sync_enabled": "1",
        "mail_sync_address": "sync@example.com",
        "mail_sync_password": "app-password",
        "mail_sync_smtp_host": "smtp.example.com",
        "mail_sync_smtp_port": "587",
        "mail_sync_smtp_security": "STARTTLS",
        "mail_sync_imap_host": "imap.example.com",
        "mail_sync_imap_port": "993",
        "mail_sync_imap_security": "SSL",
        "mail_sync_secret": "correct horse battery staple",
    }
    values.update(overrides)
    for key, value in values.items():
        settings.set(key, value)


def finished_capture(mode: CaptureMode = CaptureMode.CAPTURE, summary: dict | None = None):
    with session() as s:
        capture = Capture(
            raw_text="Angebot bis Freitag rausschicken",
            mode=mode,
            status=CaptureStatus.DONE,
            processed_at=datetime.now(),
        )
        s.add(capture)
        s.flush()
        s.add(
            ChatMessage(
                capture_id=capture.id,
                summary_json=summary or {"created": [{"id": 1, "type": "TASK", "title": "Angebot"}]},
            )
        )
        s.add(
            Item(
                type=ItemType.TASK,
                title="Angebot",
                notes="Mit Zahlen",
                category="Arbeit",
                tags=["kunde"],
                priority=Priority.HIGH,
                due_at=datetime(2026, 11, 6, 12, 0),
                source_capture_id=capture.id,
            )
        )
        return capture.id, capture.sync_id


# --- the envelope -----------------------------------------------------------


def test_round_trip_keeps_the_text():
    payload = '{"text":"Milch kaufen — äöü 日本","createdAt":123}'

    encrypted = mail_sync.encrypt("shared secret", payload)

    assert encrypted.startswith("MU1.")
    assert mail_sync.decrypt("shared secret", encrypted) == payload


def test_the_envelope_matches_the_android_implementation():
    # Produced by SyncCrypto.kt (same secret, salt 0..15, IV 0..11). A change
    # here would silently break the cross-platform mailbox.
    payload = (
        "MU1.AAECAwQFBgcICQoLDA0ODw.AAECAwQFBgcICQoL."
        "BdtuqVOaQ10QemhuseFrCQ4bpGobW_NdgLmgRA"
    )

    assert mail_sync.decrypt("correct horse battery staple", payload) == "hello äöü"


def test_the_same_text_encrypts_differently_every_time():
    assert mail_sync.encrypt("secret", "hello") != mail_sync.encrypt("secret", "hello")


def test_a_wrong_secret_cannot_decrypt():
    encrypted = mail_sync.encrypt("secret-a", "hello")

    with pytest.raises(Exception):
        mail_sync.decrypt("secret-b", encrypted)


def test_a_tampered_body_is_rejected():
    encrypted = mail_sync.encrypt("secret", "hello")
    tampered = encrypted[:-1] + ("A" if encrypted[-1] != "A" else "B")

    with pytest.raises(Exception):
        mail_sync.decrypt("secret", tampered)


def test_a_foreign_body_is_rejected():
    with pytest.raises(Exception):
        mail_sync.decrypt("secret", "not-a-sync-message")


# --- payload and mode mapping ----------------------------------------------


def test_decode_payload_rejects_other_versions():
    assert mail_sync.decode_payload('{"v":99,"syncId":"a","mode":"ASK","instance":"x"}') is None
    assert mail_sync.decode_payload('{"v":1,"syncId":"","mode":"ASK","instance":"x"}') is None
    assert mail_sync.decode_payload("not json") is None


def test_android_modes_without_a_desktop_counterpart_are_mapped():
    assert mail_sync._mode_from_wire("STRUCTURE") is CaptureMode.CAPTURE
    assert mail_sync._mode_from_wire("DAY_PLANNER") is CaptureMode.ASK
    assert mail_sync._mode_from_wire("REVIEW") is CaptureMode.REVIEW
    assert mail_sync._mode_from_wire("nonsense") is CaptureMode.CAPTURE


def test_an_android_capture_summary_becomes_a_desktop_one():
    summary = mail_sync.summary_for_desktop(
        json.dumps(
            {
                "items": [{"type": "TASK", "title": "Angebot"}],
                "commands": ["„Zahnarzt“ verschoben"],
                "skippedCommands": 1,
                "savedItemId": 7,
            }
        )
    )

    assert summary["created"] == [{"id": None, "type": "TASK", "title": "Angebot"}]
    assert summary["applied"][0]["reason"] == "„Zahnarzt“ verschoben"
    assert summary["imported"] is True
    assert len(summary["unresolved"]) == 1


def test_an_android_research_answer_carries_its_sources():
    summary = mail_sync.summary_for_desktop(
        json.dumps(
            {
                "answer": "Die Antwort.",
                "sources": [{"title": "Quelle", "url": "https://example.com"}],
            }
        )
    )

    assert summary["answer"].startswith("Die Antwort.")
    assert "https://example.com" in summary["answer"]


def test_a_desktop_summary_is_left_alone():
    original = {"created": [{"id": 1, "type": "TASK", "title": "Angebot"}]}

    assert mail_sync.summary_for_desktop(json.dumps(original)) == original


# --- outbox -----------------------------------------------------------------


def test_push_sends_each_finished_entry_once(monkeypatch):
    configure()
    capture_id, sync_id = finished_capture()
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    assert mail_sync.push_pending() == 1
    assert mail_sync.push_pending() == 0

    assert len(sent) == 1
    subject, body = sent[0]
    assert mail_sync.SUBJECT_MARKER in subject
    entry = mail_sync.decode_payload(
        mail_sync.decrypt("correct horse battery staple", body)
    )
    assert entry["syncId"] == sync_id
    assert entry["mode"] == "CAPTURE"
    assert "Angebot" in entry["summary"]
    assert entry["items"][0]["title"] == "Angebot"
    assert entry["items"][0]["priority"] == "HIGH"
    assert entry["items"][0]["dueAt"] is not None
    assert entry["items"][0]["syncId"]
    with session() as s:
        assert s.get(Capture, capture_id).synced_at is not None
    # The settings card reads this, so a successful push must not leave it
    # saying "never synced".
    assert settings.get("mail_sync_last_activity")


def test_push_does_nothing_while_the_sync_is_off(monkeypatch):
    configure(mail_sync_enabled="0")
    finished_capture()
    sent: list = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda *a: sent.append(a))

    assert mail_sync.push_pending() == 0
    assert sent == []


# --- inbox ------------------------------------------------------------------


def wire_body(summary: dict | None = None, instance: str = "other-device") -> str:
    entry = {
        "v": 1,
        "syncId": "remote-1",
        "mode": "CAPTURE",
        "text": "Von der anderen Instanz",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "summary": json.dumps(
            summary or {"items": [{"type": "TASK", "title": "Remote-Aufgabe"}]},
            ensure_ascii=False,
        ),
        "instance": instance,
    }
    return mail_sync.encrypt(
        "correct horse battery staple", json.dumps(entry, ensure_ascii=False)
    )


def test_pull_imports_a_remote_entry(monkeypatch):
    configure()
    body = wire_body()
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    assert mail_sync.pull_new() == 1

    with session() as s:
        capture = s.query(Capture).filter(Capture.sync_id == "remote-1").one()
        assert capture.raw_text == "Von der anderen Instanz"
        assert capture.status is CaptureStatus.DONE
        assert capture.synced_at is not None  # never echoed back
        message = s.query(ChatMessage).filter(ChatMessage.capture_id == capture.id).one()
        assert message.summary_json["created"][0]["title"] == "Remote-Aufgabe"
        assert message.summary_json["imported"] is True
        # The bubble is not the whole turn: the entry it reports is created here.
        item = s.query(Item).filter(Item.source_capture_id == capture.id).one()
        assert item.title == "Remote-Aufgabe"
        assert item.type is ItemType.TASK


def test_an_imported_mail_is_deleted_after_its_content_is_stored(monkeypatch):
    configure()
    body = wire_body()
    mail = mail_sync.FetchedMail("11", body)
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [mail])
    deleted: list[str] = []
    monkeypatch.setattr(mail_sync, "imap_delete", lambda c, uids: deleted.extend(uids))

    assert mail_sync.pull_new() == 1

    assert deleted == ["11"]
    with session() as s:
        assert s.query(Capture).filter(Capture.sync_id == "remote-1").count() == 1


def test_a_mail_that_could_not_be_decrypted_stays_in_the_mailbox(monkeypatch):
    configure(mail_sync_secret="right")
    wrong = mail_sync.encrypt("wrong", json.dumps({"v": 1}))
    mail = mail_sync.FetchedMail("12", wrong)
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [mail])
    deleted: list[str] = []
    monkeypatch.setattr(mail_sync, "imap_delete", lambda c, uids: deleted.extend(uids))

    with pytest.raises(RuntimeError, match="decrypt_failed"):
        mail_sync.pull_new()

    assert deleted == []


def test_the_same_mail_delivered_twice_imports_once(monkeypatch):
    configure()
    body = wire_body()
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    assert mail_sync.pull_new() == 1
    assert mail_sync.pull_new() == 0
    with session() as s:
        assert s.query(Capture).filter(Capture.sync_id == "remote-1").count() == 1


def test_an_old_import_without_items_is_repaired_once(monkeypatch):
    configure()
    body = wire_body()
    with session() as s:
        capture = Capture(
            raw_text="Von der anderen Instanz",
            mode=CaptureMode.CAPTURE,
            status=CaptureStatus.DONE,
            processed_at=datetime.now(),
            sync_id="remote-1",
            synced_at=datetime.now(),
            sync_items_imported=False,
        )
        s.add(capture)
        s.flush()
        s.add(ChatMessage(capture_id=capture.id, summary_json={"created": []}))
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    assert mail_sync.pull_new() == 0  # the turn itself is already there

    with session() as s:
        capture = s.query(Capture).filter(Capture.sync_id == "remote-1").one()
        assert capture.sync_items_imported is True
        assert s.query(Item).filter(Item.source_capture_id == capture.id).count() == 1


def test_an_instance_skips_its_own_mail(monkeypatch):
    configure()
    own = mail_sync.config().instance_id
    monkeypatch.setattr(
        mail_sync, "imap_fetch", lambda c, since, limit=300: [wire_body(instance=own)]
    )

    assert mail_sync.pull_new() == 0


def test_an_unreadable_body_with_our_envelope_is_reported(monkeypatch):
    configure(mail_sync_secret="right")
    wrong = mail_sync.encrypt("wrong", json.dumps({"v": 1}))
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [wrong])

    with pytest.raises(RuntimeError, match="decrypt_failed"):
        mail_sync.pull_new()


def test_pull_creates_the_reported_entry_with_all_its_fields(monkeypatch):
    configure()
    body = mail_sync.encrypt(
        "correct horse battery staple",
        json.dumps(
            {
                "v": 1,
                "syncId": "remote-2",
                "mode": "CAPTURE",
                "text": "Termin und Aufgabe",
                "createdAt": int(datetime.now().timestamp() * 1000),
                "summary": json.dumps({"items": [{"type": "APPOINTMENT", "title": "Kickoff"}]}),
                "instance": "other-device",
                "items": [
                    {
                        "type": "APPOINTMENT",
                        "title": "Kickoff",
                        "notes": "Raum 3",
                        "category": "Arbeit",
                        "priority": "HIGH",
                        "dueAt": int(datetime(2026, 11, 4, 10, 0).timestamp() * 1000),
                        "endAt": int(datetime(2026, 11, 4, 11, 0).timestamp() * 1000),
                        "allDay": False,
                        "tags": ["kunde"],
                        "done": False,
                        "recurrence": None,
                        "archivedAt": None,
                        "createdAt": int(datetime.now().timestamp() * 1000),
                    }
                ],
            },
            ensure_ascii=False,
        ),
    )
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    assert mail_sync.pull_new() == 1

    with session() as s:
        capture = s.query(Capture).filter(Capture.sync_id == "remote-2").one()
        item = s.query(Item).filter(Item.source_capture_id == capture.id).one()
        assert item.type is ItemType.APPOINTMENT
        assert item.title == "Kickoff"
        assert item.notes == "Raum 3"
        assert item.category == "Arbeit"
        assert item.priority is Priority.HIGH
        assert item.due_at == datetime(2026, 11, 4, 10, 0)
        assert item.end_at == datetime(2026, 11, 4, 11, 0)
        assert item.tags == ["kunde"]


def test_an_android_shopping_item_arrives_as_a_shopping_item(monkeypatch):
    configure()
    body = wire_body(summary={"items": [{"type": "SHOPPING_ITEM", "title": "Milch"}]})
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    mail_sync.pull_new()

    with session() as s:
        item = s.query(Item).filter(Item.title == "Milch").one()
        assert item.type is ItemType.SHOPPING_ITEM


# --- changed and completed entries -----------------------------------------


def test_a_changed_item_is_sent_as_its_own_event(monkeypatch):
    configure()
    item = items_service.create(ItemType.TASK, "Alter Titel")
    assert mail_sync.push_item_events() == 0  # first run hashes the backlog silently
    items_service.update(item.id, title="Neuer Titel", notes="Mit Text")
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    assert mail_sync.push_item_events() == 1
    assert mail_sync.push_item_events() == 0  # the hash is now the sent state

    assert "ITEMS" in sent[0][0]
    event = mail_sync.decode_payload(
        mail_sync.decrypt("correct horse battery staple", sent[0][1])
    )
    assert event["kind"] == "items"
    assert event["items"][0]["title"] == "Neuer Titel"
    assert event["items"][0]["notes"] == "Mit Text"
    assert event["items"][0]["syncId"] == item.sync_id


def test_an_item_event_updates_the_entry_and_writes_a_history_line(monkeypatch):
    configure()
    item = items_service.create(ItemType.TASK, "Alter Titel")
    snapshot = mail_sync._wire_item(item)
    snapshot["title"] = "Neuer Titel"
    snapshot["notes"] = "Der neue Text"
    event = {
        "v": 1,
        "kind": "items",
        "eventId": "event-1",
        "instance": "other-device",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "items": [snapshot],
    }
    body = mail_sync.encrypt(
        "correct horse battery staple", json.dumps(event, ensure_ascii=False)
    )
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    assert mail_sync.pull_new() == 1
    assert mail_sync.pull_new() == 0  # the same event delivered twice is a no-op

    with session() as s:
        changed = s.get(Item, item.id)
        assert changed.title == "Neuer Titel"
        assert changed.notes == "Der neue Text"
        assert s.query(ItemEvent).filter(ItemEvent.item_id == item.id).count() == 1


def test_a_completed_item_event_marks_it_done(monkeypatch):
    configure()
    item = items_service.create(ItemType.TASK, "Abhaken")
    snapshot = mail_sync._wire_item(item)
    snapshot["done"] = True
    snapshot["doneAt"] = int(datetime.now().timestamp() * 1000)
    event = {
        "v": 1,
        "kind": "items",
        "eventId": "event-2",
        "instance": "other-device",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "items": [snapshot],
    }
    body = mail_sync.encrypt(
        "correct horse battery staple", json.dumps(event, ensure_ascii=False)
    )
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    mail_sync.pull_new()

    with session() as s:
        assert s.get(Item, item.id).done is True


# --- the run ----------------------------------------------------------------


def test_run_reports_both_directions(monkeypatch):
    configure()
    monkeypatch.setattr(mail_sync, "push_pending", lambda: 2)
    monkeypatch.setattr(mail_sync, "pull_new", lambda: 3)

    report = mail_sync.run()

    assert (report.sent, report.received, report.error) == (2, 3, "")
    assert settings.get("mail_sync_last_error") == ""
    assert settings.get("mail_sync_last_sync")


def test_a_failing_send_does_not_stop_the_import(monkeypatch):
    configure()

    def boom():
        raise OSError("smtp down")

    monkeypatch.setattr(mail_sync, "push_pending", boom)
    monkeypatch.setattr(mail_sync, "pull_new", lambda: 1)

    report = mail_sync.run()

    assert report.received == 1
    assert "smtp down" in report.error
    assert settings.get("mail_sync_last_error") == "smtp down"


def test_calendar_mirrors_are_never_mailed(monkeypatch):
    """Both instances subscribe to the same .ics; a mirror is not a change."""
    configure()
    assert mail_sync.push_item_events() == 0  # baseline
    with session() as s:
        s.add(Item(type=ItemType.APPOINTMENT, title="Refinement", category="Kalender"))
        s.add(Item(type=ItemType.APPOINTMENT, title="Kickoff", external_source="ics"))
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    assert mail_sync.push_item_events() == 0
    assert sent == []


def test_a_calendar_snapshot_in_an_item_event_is_ignored(monkeypatch):
    configure()
    event = {
        "v": 1,
        "kind": "items",
        "eventId": "calendar-event",
        "instance": "other-device",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "items": [
            {
                "syncId": "calendar-1",
                "type": "APPOINTMENT",
                "title": "Refinement",
                "category": "Kalender",
            }
        ],
    }
    body = mail_sync.encrypt(
        "correct horse battery staple", json.dumps(event, ensure_ascii=False)
    )
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    assert mail_sync.pull_new() == 0
    with session() as s:
        assert s.query(Item).filter(Item.sync_id == "calendar-1").one_or_none() is None
