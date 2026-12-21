"""Encrypted mail sync: envelope, payload, outbox, inbox and compatibility.

The SMTP/IMAP calls are replaced in these tests — what is checked is the part
that is easy to get wrong and expensive to debug against a real mailbox: the
ciphertext (including its Android-compatible envelope), the stable ids that
make delivery idempotent, and the translation of an Android summary into what
the desktop bubble can render.
"""

from __future__ import annotations

import imaplib
import json
import ssl
from datetime import datetime, timedelta

import pytest

from guppi.db.engine import session
from guppi.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    Item,
    ItemEvent,
    ItemType,
    Priority,
)
from guppi.services import items as items_service
from guppi.services import mail_sync
from guppi.services import settings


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

    assert encrypted.startswith("GUPPI1.")
    assert mail_sync.decrypt("shared secret", encrypted) == payload


def test_the_envelope_matches_the_android_implementation():
    # Produced by SyncCrypto.kt (same secret, salt 0..15, IV 0..11). A change
    # here would silently break the cross-platform mailbox.
    payload = (
        "GUPPI1.AAECAwQFBgcICQoLDA0ODw.AAECAwQFBgcICQoL."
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


def test_the_collected_entries_travel_in_one_mail(monkeypatch):
    configure(mail_sync_batch_size="1")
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
    assert entry["kind"] == "bundle"
    turn = entry["captures"][0]
    assert turn["syncId"] == sync_id
    assert turn["mode"] == "CAPTURE"
    assert "Angebot" in turn["summary"]
    assert turn["items"][0]["title"] == "Angebot"
    assert turn["items"][0]["priority"] == "HIGH"
    assert turn["items"][0]["dueAt"] is not None
    assert turn["items"][0]["syncId"]
    with session() as s:
        assert s.get(Capture, capture_id).synced_at is not None
    # The settings card reads this, so a successful push must not leave it
    # saying "never synced".
    assert settings.get("mail_sync_last_activity")


def test_the_entries_wait_for_the_threshold(monkeypatch):
    """Nothing leaves the machine before enough entries have gathered."""
    configure(mail_sync_batch_size="3")
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    finished_capture()
    assert mail_sync.push_pending() == 0
    assert sent == []

    finished_capture()
    assert mail_sync.push_pending() == 0
    assert sent == []

    finished_capture()
    assert mail_sync.push_pending() == 3
    assert len(sent) == 1  # and all three in one mail
    entry = mail_sync.decode_payload(
        mail_sync.decrypt("correct horse battery staple", sent[0][1])
    )
    assert len(entry["captures"]) == 3


def test_the_sync_routine_may_send_fewer_entries_than_the_threshold(monkeypatch):
    configure(mail_sync_batch_size="10")
    finished_capture()
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    assert mail_sync.push_pending() == 0
    assert sent == []

    assert mail_sync.push_pending(force=True) == 1
    assert len(sent) == 1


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


def test_a_changed_item_travels_in_the_bundle(monkeypatch):
    configure(mail_sync_batch_size="1")
    item = items_service.create(ItemType.TASK, "Alter Titel")
    assert mail_sync.push_pending(force=True) == 0  # first run hashes the backlog silently
    items_service.update(item.id, title="Neuer Titel", notes="Mit Text")
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    assert mail_sync.push_pending() == 1
    assert mail_sync.push_pending() == 0  # the hash is now the sent state

    assert "BUNDLE" in sent[0][0]
    event = mail_sync.decode_payload(
        mail_sync.decrypt("correct horse battery staple", sent[0][1])
    )
    assert event["kind"] == "bundle"
    assert event["items"][0]["title"] == "Neuer Titel"
    assert event["items"][0]["notes"] == "Mit Text"
    assert event["items"][0]["syncId"] == item.sync_id


def test_a_bundle_is_imported(monkeypatch):
    """The other side stores the turns and the changed entries of a bundle."""
    configure()
    turn = {
        "v": 1,
        "kind": "chat",
        "syncId": "bundle-turn",
        "mode": "CAPTURE",
        "text": "Aus dem Bündel",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "summary": json.dumps(
            {"items": [{"type": "TASK", "title": "Bündel-Aufgabe"}]},
            ensure_ascii=False,
        ),
        "instance": "other-device",
        "items": [],
    }
    entry = {
        "v": 1,
        "kind": "bundle",
        "eventId": "bundle-1",
        "instance": "other-device",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "captures": [turn],
        "items": [
            {
                "syncId": "bundle-item",
                "type": "TASK",
                "title": "Geänderter Eintrag",
                "priority": "NONE",
                "tags": [],
            }
        ],
    }
    body = mail_sync.encrypt(
        "correct horse battery staple", json.dumps(entry, ensure_ascii=False)
    )
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])

    # The turn and the changed entry are two new things.
    assert mail_sync.pull_new() == 2
    assert mail_sync.pull_new() == 0  # the same bundle delivered twice is a no-op

    with session() as s:
        capture = s.query(Capture).filter(Capture.sync_id == "bundle-turn").one()
        assert capture.raw_text == "Aus dem Bündel"
        item = s.query(Item).filter(Item.sync_id == "bundle-item").one()
        assert item.title == "Geänderter Eintrag"


def test_every_change_of_an_entry_reaches_the_mail(monkeypatch):
    """Each field that travels must change the fingerprint — otherwise the
    change stays on this machine for ever."""
    configure(mail_sync_batch_size="1")
    item = items_service.create(ItemType.TASK, "Titel")
    assert mail_sync.push_pending(force=True) == 0  # first run hashes the backlog silently
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    changes = (
        ("title", "Neuer Titel"),
        ("notes", "Mit Text"),
        ("category", "Arbeit"),
        ("tags", ["kunde"]),
        ("due_at", datetime(2026, 11, 6, 12, 0)),
        ("end_at", datetime(2026, 11, 6, 13, 0)),
        ("all_day", True),
        ("priority", Priority.LOW),
        ("recurrence", "weekly:1"),
        ("done", True),
        ("done_at", datetime(2026, 11, 6, 12, 0)),
        ("archived_at", datetime(2026, 11, 6, 12, 0)),
    )
    for number, (field, value) in enumerate(changes, start=1):
        items_service.update(item.id, **{field: value})
        assert mail_sync.push_pending() == 1, f"{field} reaches the other instance"
        assert len(sent) == number

    event = mail_sync.decode_payload(
        mail_sync.decrypt("correct horse battery staple", sent[-1][1])
    )
    snapshot = event["items"][0]
    assert snapshot["title"] == "Neuer Titel"
    assert snapshot["notes"] == "Mit Text"
    assert snapshot["category"] == "Arbeit"
    assert snapshot["tags"] == ["kunde"]
    assert snapshot["dueAt"] is not None
    assert snapshot["endAt"] is not None
    assert snapshot["allDay"] is True
    assert snapshot["priority"] == "LOW"
    assert snapshot["recurrence"] == "weekly:1"
    assert snapshot["done"] is True
    assert snapshot["doneAt"] is not None
    assert snapshot["archivedAt"] is not None


def test_an_archived_entry_arrives_as_archived(monkeypatch):
    configure()
    item = items_service.create(ItemType.TASK, "Weg damit")
    snapshot = mail_sync._wire_item(item)
    snapshot["archivedAt"] = int(datetime.now().timestamp() * 1000)
    event = {
        "v": 1,
        "kind": "items",
        "eventId": "archive-event",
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
        assert s.get(Item, item.id).archived_at is not None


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
    monkeypatch.setattr(mail_sync, "push_pending", lambda **kwargs: 2)
    monkeypatch.setattr(mail_sync, "pull_new", lambda: 3)

    report = mail_sync.run()

    assert (report.sent, report.received, report.error) == (2, 3, "")
    assert settings.get("mail_sync_last_error") == ""
    assert settings.get("mail_sync_last_sync")


def test_a_failing_send_does_not_stop_the_import(monkeypatch):
    configure()

    def boom(**kwargs):
        raise OSError("smtp down")

    monkeypatch.setattr(mail_sync, "push_pending", boom)
    monkeypatch.setattr(mail_sync, "pull_new", lambda: 1)

    report = mail_sync.run()

    assert report.received == 1
    assert "smtp down" in report.error
    assert settings.get("mail_sync_last_error") == "smtp down"


def _mail_events() -> int:
    with session() as s:
        return len(s.query(ItemEvent).filter(ItemEvent.kind == "sync_mail").all())


def _pull_raises(monkeypatch, error: BaseException) -> None:
    def pull():
        raise error

    monkeypatch.setattr(mail_sync, "push_pending", lambda **kwargs: 0)
    monkeypatch.setattr(mail_sync, "pull_new", pull)


def test_a_first_offline_failure_is_quiet_and_retried_in_a_minute(monkeypatch):
    """04.12.: the app pulled at 07:23:26, the network stood at 07:24:19 — the calendar
    stayed quiet (E127), the chat sync wrote a failure into the history."""
    import socket

    configure()
    now = datetime.now()
    _pull_raises(monkeypatch, socket.gaierror(-3, "Temporary failure in name resolution"))

    report = mail_sync.run(now)

    assert report.error and report.quiet
    assert _mail_events() == 0
    assert mail_sync.is_due(now + timedelta(seconds=30)) is False
    assert mail_sync.is_due(now + timedelta(minutes=1)) is True


def test_a_network_late_by_minutes_stays_quiet(monkeypatch):
    """08.12.: app 13:22, network 13:24:08 — one quiet minute was not enough (E186)."""
    configure()
    now = datetime.now()
    _pull_raises(monkeypatch, TimeoutError("timed out"))

    assert all(mail_sync.run(now + timedelta(minutes=minute)).quiet for minute in range(5))
    assert _mail_events() == 0


def test_an_offline_failure_past_the_grace_is_reported(monkeypatch):
    configure()
    now = datetime.now()
    _pull_raises(monkeypatch, TimeoutError("timed out"))

    mail_sync.run(now)
    late = mail_sync.run(now + timedelta(minutes=5))

    assert not late.quiet
    assert _mail_events() == 1
    assert mail_sync.is_due(now + timedelta(minutes=6)) is False


@pytest.mark.parametrize(
    "error",
    [
        imaplib.IMAP4.error("AUTHENTICATIONFAILED"),
        ssl.SSLCertVerificationError("certificate verify failed"),
        ValueError("broken payload"),
    ],
)
def test_what_a_minute_does_not_cure_is_never_quiet(monkeypatch, error):
    configure()
    _pull_raises(monkeypatch, error)

    report = mail_sync.run(datetime.now())

    assert report.error and not report.quiet
    assert _mail_events() == 1


def test_one_direction_reached_means_the_network_is_up(monkeypatch):
    configure()
    monkeypatch.setattr(mail_sync, "push_pending", lambda **kwargs: 1)
    monkeypatch.setattr(mail_sync, "pull_new", lambda: (_ for _ in ()).throw(TimeoutError("slow")))

    assert not mail_sync.run(datetime.now()).quiet


def test_calendar_mirrors_are_never_mailed(monkeypatch):
    """Both instances subscribe to the same .ics; a mirror is not a change."""
    configure()
    assert mail_sync.push_pending(force=True) == 0  # baseline
    with session() as s:
        s.add(Item(type=ItemType.APPOINTMENT, title="Refinement", category="Kalender"))
        s.add(Item(type=ItemType.APPOINTMENT, title="Kickoff", external_source="ics"))
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(mail_sync, "smtp_send", lambda c, subject, body: sent.append((subject, body)))

    assert mail_sync.push_pending(force=True) == 0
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


def _item_event_body(event_id: str, **snapshot_fields) -> str:
    snapshot = mail_sync._wire_item(items_service.create(ItemType.TASK, f"Aufgabe {event_id}"))
    snapshot.update(snapshot_fields)
    snapshot["syncId"] = f"sync-{event_id}"
    event = {
        "v": 1,
        "kind": "items",
        "eventId": event_id,
        "instance": "other-device",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "items": [snapshot],
    }
    return mail_sync.encrypt("correct horse battery staple", json.dumps(event, ensure_ascii=False))


def test_one_poison_mail_does_not_abort_the_import(monkeypatch):
    configure()
    entry = json.loads(
        mail_sync.decrypt("correct horse battery staple", wire_body())
    )
    entry.update(syncId="poison-1", createdAt=1e30)  # no such moment
    poison = mail_sync.FetchedMail(
        "1", mail_sync.encrypt("correct horse battery staple", json.dumps(entry))
    )
    out_of_range_due = mail_sync.FetchedMail("2", _item_event_body("far", dueAt=1e30))
    good = mail_sync.FetchedMail("3", wire_body())
    monkeypatch.setattr(
        mail_sync, "imap_fetch", lambda c, since, limit=300: [poison, out_of_range_due, good]
    )
    deleted: list[str] = []
    monkeypatch.setattr(mail_sync, "imap_delete", lambda c, uids: deleted.extend(uids))

    assert mail_sync.pull_new() == 2  # the entry with the far due date, and the good one

    assert sorted(deleted) == ["1", "2", "3"]  # the poison mail is handled, not retried forever
    assert settings.get("mail_sync_last_scan")
    with session() as s:
        assert s.query(Capture).filter(Capture.sync_id == "remote-1").count() == 1
        assert s.query(Capture).filter(Capture.sync_id == "poison-1").count() == 0
        far = s.query(Item).filter(Item.sync_id == "sync-far").one()
        assert far.due_at is None


@pytest.mark.parametrize("error", [KeyError("x"), TypeError("x"), AttributeError("x"), OSError("x")])
def test_a_programming_error_leaves_the_mail_on_the_server(monkeypatch, caplog, error):
    configure()
    broken = mail_sync.FetchedMail("1", wire_body())
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [broken])
    deleted: list[str] = []
    monkeypatch.setattr(mail_sync, "imap_delete", lambda c, uids: deleted.extend(uids))

    def explode(entry, imported_at):
        raise error

    monkeypatch.setattr(mail_sync, "_import_entry", explode)

    with caplog.at_level("ERROR", logger=mail_sync.log.name):
        assert mail_sync.pull_new() == 0

    assert deleted == []  # a bug in this app must not destroy the user's mail
    assert any(record.levelname == "ERROR" for record in caplog.records)


def test_the_scan_goes_on_after_an_unexpected_error(monkeypatch):
    configure()
    first = mail_sync.FetchedMail("1", wire_body())
    second = mail_sync.FetchedMail("2", wire_body())
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [first, second])
    deleted: list[str] = []
    monkeypatch.setattr(mail_sync, "imap_delete", lambda c, uids: deleted.extend(uids))
    real = mail_sync._import_entry
    calls = []

    def flaky(entry, imported_at):
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("bug")
        return real(entry, imported_at)

    monkeypatch.setattr(mail_sync, "_import_entry", flaky)

    assert mail_sync.pull_new() == 1
    assert deleted == ["2"]


def test_out_of_range_moments_are_ignored_not_raised():
    assert mail_sync._optional_datetime(1e30) is None
    assert mail_sync._optional_datetime(float("inf")) is None
    with pytest.raises(ValueError):
        mail_sync._datetime(10**30)


class _FailingConnection:
    """A connection that opens fine and fails on the next step."""

    def __init__(self, *args, **kwargs):
        self.closed = []

    def starttls(self, *args, **kwargs):
        raise OSError("tls failed")

    def login(self, *args, **kwargs):
        raise OSError("login failed")

    def quit(self):
        self.closed.append("quit")

    def logout(self):
        self.closed.append("logout")

    def close(self):
        self.closed.append("close")


@pytest.mark.parametrize("call", ["smtp_send", "imap_append", "imap_fetch", "imap_delete"])
def test_a_connection_is_closed_when_the_setup_fails(monkeypatch, call):
    configure(mail_sync_smtp_security="STARTTLS", mail_sync_imap_security="STARTTLS")
    opened: list[_FailingConnection] = []

    def make(*args, **kwargs):
        connection = _FailingConnection()
        opened.append(connection)
        return connection

    monkeypatch.setattr(mail_sync.smtplib, "SMTP", make)
    monkeypatch.setattr(mail_sync.imaplib, "IMAP4", make)
    config_ = mail_sync.config()
    calls = {
        "smtp_send": lambda: mail_sync.smtp_send(config_, "s", "b"),
        "imap_append": lambda: mail_sync.imap_append(config_, b"x"),
        "imap_fetch": lambda: mail_sync.imap_fetch(config_, datetime.now()),
        "imap_delete": lambda: mail_sync.imap_delete(config_, ["1"]),
    }

    with pytest.raises(OSError):
        calls[call]()

    assert len(opened) == 1 and opened[0].closed, "the half-open connection leaked"


def test_plans_and_their_steps_travel_with_their_structure():
    from guppi.services import planner
    from guppi.db.models import PlanKind

    configure()
    mail_sync.collect_outgoing()  # first run: the backlog is only remembered
    plan = planner.create_plan("KW 1", PlanKind.WEEK, datetime(2027, 1, 4), datetime(2027, 1, 10, 23, 59))
    step = items_service.create(ItemType.TASK, "Schritt")
    planner.attach(plan.id, step.id)
    nested = items_service.create(ItemType.TASK, "Unterschritt")
    planner.attach(plan.id, nested.id)
    planner.set_parent(nested.id, step.id)
    items_service.create(ItemType.TASK, "Normale Aufgabe")

    outgoing = mail_sync.collect_outgoing()

    by_title = {snapshot["title"]: snapshot for snapshot in outgoing.items}
    assert set(by_title) == {"KW 1", "Schritt", "Unterschritt", "Normale Aufgabe"}
    assert by_title["KW 1"]["planKind"] == "WEEK"
    assert by_title["KW 1"]["parentSyncId"] is None
    assert by_title["Schritt"]["parentSyncId"] == plan.sync_id
    assert by_title["Unterschritt"]["parentSyncId"] == step.sync_id
    assert by_title["Normale Aufgabe"]["parentSyncId"] is None


def test_the_plan_fields_do_not_change_an_ordinary_entry_fingerprint():
    """The first sync after plans started to travel must not re-send every entry (task 1799)."""
    configure()
    item = items_service.create(ItemType.TASK, "x")
    wire = mail_sync._wire_item(item)
    canonical = mail_sync._canonical(wire)

    assert {"planKind", "startAt", "isMilestone", "parentSyncId"}.isdisjoint(canonical)
    # Present but empty hashes the same as absent: the wire always carries the keys now.
    assert mail_sync._canonical({**wire, "planKind": None, "startAt": None, "isMilestone": False,
                                 "parentSyncId": None}) == canonical


def test_a_plan_made_by_a_turn_is_in_its_payload():
    from guppi.services import planner
    from guppi.db.models import PlanKind

    configure()
    capture_id, _ = finished_capture()
    plan = planner.create_plan("KW 1", PlanKind.WEEK, datetime(2027, 1, 4), datetime(2027, 1, 10, 23, 59))
    items_service.update(plan.id, source_capture_id=capture_id)

    outgoing = mail_sync.collect_outgoing()

    titles = [item["title"] for capture in outgoing.captures for item in capture.get("items", [])]
    assert "KW 1" in titles and "Angebot" in titles


@pytest.mark.parametrize(
    ("lang", "count", "text"),
    [
        ("de", 1, "1 Eintrag ans Postfach gesendet"),
        ("de", 4, "4 Einträge ans Postfach gesendet"),
        ("en", 1, "1 entry sent to the mailbox"),
        ("en", 4, "4 entries sent to the mailbox"),
    ],
)
def test_sent_notice_is_translated_with_singular_and_plural(lang, count, text):
    from guppi import i18n

    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        assert mail_sync.sent_notice(count) == text
    finally:
        i18n.set_language(previous)


@pytest.mark.parametrize(
    ("lang", "text"),
    [("de", "Eine andere GUPPI-Instanz verarbeitet die Queue. Erfasstes wird gespeichert und dort verarbeitet."),
     ("en", "Another GUPPI instance is processing the queue. Captures are saved and will be processed there.")],
)
def test_other_instance_notice_is_translated(lang, text):
    from guppi import i18n
    from guppi.web import runtime

    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        assert runtime.other_instance_notice() == text
    finally:
        i18n.set_language(previous)
