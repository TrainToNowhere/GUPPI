"""Encrypted chat sync between instances through one shared mail mailbox.

The desktop counterpart of the Android feature: the finished chat entries and
the entries that changed are collected and travel together in one encrypted
mail, and the same mailbox is scanned over IMAP for entries from the other
instances. Both sides use the same wire format
(`GUPPI1.<salt>.<iv>.<ciphertext+tag>`), so a phone and a desktop can share a
mailbox — the payload is AES-256-GCM with a key derived from a shared secret
via PBKDF2-HMAC-SHA256, exactly what `sync/SyncCrypto.kt` does on Android.

Nothing leaves the machine right away: the entries gather in the outbox and
are sent in one mail once the threshold is reached. The sync routine may send
fewer entries than the threshold asks for — a collected mail must not wait
forever.

Deduplication is by `Capture.sync_id`, not by mail id: a provider can deliver a
mail twice, a sender can retry after a timeout, and a sent copy may land in the
inbox. Imported entries are stamped as already synced so they are never echoed
back to their origin.

Only the standard library is used for SMTP/IMAP; `cryptography` provides the
AES-GCM primitive.
"""

from __future__ import annotations

import base64
import hashlib
import imaplib
import json
import logging
import os
import platform
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import (
    Capture,
    CaptureMode,
    CaptureStatus,
    ChatMessage,
    Item,
    ItemEvent,
    ItemType,
    PlanKind,
    Priority,
)
from guppi.i18n import t
from guppi.services import activity, planner, settings, sync_retry

log = logging.getLogger(__name__)

# Every sync mail carries this in its subject, and the scan searches for it.
SUBJECT_MARKER = "[GUPPI-Sync]"
# With no previous scan, look back a month instead of reading the whole mailbox.
FIRST_SCAN_DAYS = 30
# A day of overlap: a mail can be delivered with a slightly older received date
# than the last scan, and deduplication makes reading a message twice harmless.
SCAN_OVERLAP = timedelta(days=1)
# An instance's own mail stays in the mailbox for the others as long as a first scan looks back: the receiver deletes
# it after its import. Deleted at the sender's next scan, it was gone before a phone that scans later had read it (E170).
OWN_MAIL_KEEP = timedelta(days=FIRST_SCAN_DAYS)
# WorkManager's minimum interval on Android; keeping the same rhythm on both
# sides means "sync" means the same thing whichever device is open.
SYNC_INTERVAL = timedelta(minutes=15)
# How many entries gather before they travel in one mail. The sync routine
# may send fewer — the mail waits for the threshold, not forever.
DEFAULT_BATCH_SIZE = 10
WIRE_VERSION = 1
TIME_LIMIT = 20  # seconds for every SMTP/IMAP operation

SALT_BYTES = 16
IV_BYTES = 12
PBKDF2_ITERATIONS = 60_000
KEY_BYTES = 32

SSL = "SSL"
STARTTLS = "STARTTLS"
NONE = "NONE"
SECURITIES = (SSL, STARTTLS, NONE)

# Calendar subscriptions are mirrored on every instance from the same .ics.
# Sending those mirrors over mail would duplicate them next to the feed's own
# appointment, and every window shift would put them back in the outbox.
# The same holds for tasks pulled from Jira and Confluence (atlassian_sync).
CALENDAR_CATEGORY = "Kalender"
CALENDAR_SOURCES = {"ics", "jira", "confluence"}

# Android modes the desktop has no counterpart for. A structured stream of
# thoughts is still a capture; a day plan is an answer.
WIRE_TO_MODE = {
    **{mode.value: mode for mode in CaptureMode},
    "STRUCTURE": CaptureMode.CAPTURE,
    "DAY_PLANNER": CaptureMode.ASK,
}


# --- configuration ----------------------------------------------------------


@dataclass(frozen=True)
class FetchedMail:
    """One sync mail and the UID needed to remove it after it is stored."""

    uid: str
    body: str


@dataclass(frozen=True)
class MailConfig:
    enabled: bool = False
    address: str = ""
    password: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = STARTTLS
    imap_host: str = ""
    imap_port: int = 993
    imap_security: str = SSL
    secret: str = ""
    instance_id: str = ""

    @property
    def is_complete(self) -> bool:
        return bool(
            self.enabled
            and self.address.strip()
            and self.password
            and self.smtp_host.strip()
            and 1 <= self.smtp_port <= 65535
            and self.imap_host.strip()
            and 1 <= self.imap_port <= 65535
            and self.secret
        )


def _value(values: dict, key: str, default: str = "") -> str:
    raw = values.get(key)
    return default if raw is None else str(raw)


def _port(raw: str, default: int) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def instance_id() -> str:
    """Stable id of this installation, different after a backup restored elsewhere.

    A restored database would otherwise carry the origin's id, and two machines
    sharing it would ignore each other's messages as their own. The stored seed
    is therefore mixed with the machine it runs on.
    """
    seed = (settings.get("mail_sync_instance_seed") or "").strip()
    if not seed:
        seed = uuid.uuid4().hex
        settings.set("mail_sync_instance_seed", seed)
    fingerprint = f"{platform.node()}|{uuid.getnode()}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{seed}|{fingerprint}"))


def config() -> MailConfig:
    values = settings.all_with_defaults()
    return MailConfig(
        enabled=_value(values, "mail_sync_enabled", "0") == "1",
        address=_value(values, "mail_sync_address"),
        password=_value(values, "mail_sync_password"),
        smtp_host=_value(values, "mail_sync_smtp_host"),
        smtp_port=_port(_value(values, "mail_sync_smtp_port", "587"), 587),
        smtp_security=_value(values, "mail_sync_smtp_security", STARTTLS),
        imap_host=_value(values, "mail_sync_imap_host"),
        imap_port=_port(_value(values, "mail_sync_imap_port", "993"), 993),
        imap_security=_value(values, "mail_sync_imap_security", SSL),
        secret=_value(values, "mail_sync_secret"),
        instance_id=instance_id(),
    )


# --- encryption -------------------------------------------------------------


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(raw: str) -> bytes:
    return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


def _derive_key(secret: str, salt: bytes) -> bytes:
    return PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_BYTES,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    ).derive(secret.encode("utf-8"))


def encrypt(secret: str, plaintext: str) -> str:
    """The exact envelope Android's SyncCrypto writes."""
    if not secret:
        raise ValueError("empty sync secret")
    salt = os.urandom(SALT_BYTES)
    iv = os.urandom(IV_BYTES)
    encrypted = AESGCM(_derive_key(secret, salt)).encrypt(iv, plaintext.encode("utf-8"), None)
    return f"GUPPI1.{_b64e(salt)}.{_b64e(iv)}.{_b64e(encrypted)}"


def decrypt(secret: str, payload: str) -> str:
    parts = (payload or "").strip().split(".")
    if len(parts) != 4 or parts[0] != "GUPPI1":
        raise ValueError("not a GUPPI sync message")
    salt, iv, encrypted = _b64d(parts[1]), _b64d(parts[2]), _b64d(parts[3])
    return AESGCM(_derive_key(secret, salt)).decrypt(iv, encrypted, None).decode("utf-8")


# --- payload ----------------------------------------------------------------


def _millis(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _datetime(millis: int) -> datetime:
    """Epoch milliseconds as local time. ValueError for a moment that does not exist."""
    try:
        return datetime.fromtimestamp(millis / 1000)
    except (OverflowError, OSError) as error:  # Infinity, year 10000, ...
        raise ValueError(f"moment out of range: {millis!r}") from error


def _wire_item(item: Item, parent_sync_id: str | None = None) -> dict:
    return {
        "syncId": item.sync_id or "",
        "type": item.type.value,
        "title": item.title,
        "notes": item.notes,
        "category": item.category,
        "priority": item.priority.value if item.priority is not None else "NONE",
        "dueAt": _millis(item.due_at) if item.due_at else None,
        "endAt": _millis(item.end_at) if item.end_at else None,
        "allDay": bool(item.all_day),
        "listName": None,
        "quantity": None,
        "tags": list(item.tags or []),
        "done": bool(item.done),
        "doneAt": _millis(item.done_at) if item.done_at else None,
        "recurrence": item.recurrence,
        "recurrenceExceptions": list(item.recurrence_exceptions or []),
        "archivedAt": _millis(item.archived_at) if item.archived_at else None,
        "createdAt": _millis(item.created_at) if item.created_at else None,
        # The planner (services/planner.py): a plan root and its steps. The parent travels as a sync id — a local
        # row id means nothing on the other side — and is resolved there once every snapshot is in.
        "startAt": _millis(item.start_at) if item.start_at else None,
        "planKind": item.plan_kind.value if item.plan_kind is not None else None,
        "isMilestone": bool(item.is_milestone),
        "parentSyncId": parent_sync_id,
        # Only a summary of the text as it is now travels (the user, 2026-12-04): a stale one would arrive as current.
        "summary": _current_summary(item),
    }


def _current_summary(item: Item) -> str | None:
    from guppi.services import summaries

    return item.summary if item.summary and item.summary_hash == summaries._hash(item) else None


# Keys of a created entry in a summary that the desktop keeps for itself: the
# wire format is shared with the Android app and stays exactly as it was.
DESKTOP_ONLY_ENTRY_KEYS = ("due_at", "end_at", "all_day")


def _wire_summary(summary: dict | None, sync_ids: dict[int, str] | None = None) -> dict:
    """The bubble as it travels. Each created entry names its sync id: the receiver's ids are its own (task 1638)."""
    summary = dict(summary or {})
    sync_ids = sync_ids or {}
    if isinstance(summary.get("created"), list):
        summary["created"] = [
            {
                **{k: v for k, v in entry.items() if k not in DESKTOP_ONLY_ENTRY_KEYS},
                **({"syncId": sync_ids[entry["id"]]} if entry.get("id") in sync_ids else {}),
            }
            if isinstance(entry, dict)
            else entry
            for entry in summary["created"]
        ]
    return summary


def payload(
    capture: Capture,
    message: ChatMessage | None,
    instance: str,
    items: list[Item] | None = None,
    parents: dict[int, str | None] | None = None,
) -> dict:
    return {
        "v": WIRE_VERSION,
        "kind": "chat",
        "syncId": capture.sync_id,
        "mode": capture.mode.value,
        "text": capture.raw_text or "",
        "createdAt": _millis(capture.created_at),
        "summary": json.dumps(
            _wire_summary(
                message.summary_json if message is not None else {},
                {item.id: item.sync_id for item in (items or []) if item.sync_id},
            ),
            ensure_ascii=False,
        ),
        "instance": instance,
        "items": [_wire_item(item, (parents or {}).get(item.parent_id)) for item in (items or [])],
    }


def _canonical(source: dict) -> dict:
    """Every field that travels — and every field whose change must be noticed.

    A field that is missing here does not change the fingerprint, so a change
    of it would never reach the other instance: the end of an appointment and
    the all-day flag belong here just as much as the title.
    """
    tags = source.get("tags")
    canonical = {
        "type": str(source.get("type") or ""),
        "title": str(source.get("title") or ""),
        "notes": source.get("notes"),
        "category": source.get("category"),
        "priority": str(source.get("priority") or "NONE"),
        "dueAt": source.get("dueAt"),
        "endAt": source.get("endAt"),
        "allDay": bool(source.get("allDay")),
        "listName": source.get("listName"),
        "quantity": source.get("quantity"),
        "tags": sorted(str(tag) for tag in tags) if isinstance(tags, list) else [],
        "done": bool(source.get("done")),
        "doneAt": source.get("doneAt"),
        "recurrence": source.get("recurrence"),
        "recurrenceExceptions": sorted(str(value) for value in (source.get("recurrenceExceptions") or [])),
        "archivedAt": source.get("archivedAt"),
        "summary": source.get("summary") or None,
    }
    # The planner's fields only when they carry something: so an ordinary entry's fingerprint is exactly what it
    # was before plans travelled, and the first run after this change does not re-send the whole database.
    if source.get("planKind"):
        canonical["planKind"] = str(source["planKind"])
    if source.get("startAt"):
        canonical["startAt"] = source["startAt"]
    if source.get("isMilestone"):
        canonical["isMilestone"] = True
    if source.get("parentSyncId"):
        canonical["parentSyncId"] = str(source["parentSyncId"])
    return canonical


def _hash(source: dict) -> str:
    """Local fingerprint of the synced fields — no wire meaning on the other side."""
    canonical = json.dumps(_canonical(source), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _item_hash(item: Item, parent_sync_id: str | None = None) -> str:
    return _hash(_wire_item(item, parent_sync_id))


def _parent_sync_id(item: Item, s=None) -> str | None:
    """The sync id of an entry's plan parent, looked up locally (a row id means nothing elsewhere)."""
    if item.parent_id is None:
        return None
    if s is None:
        with session() as own:
            parent = own.get(Item, item.parent_id)
    else:
        parent = s.get(Item, item.parent_id)
    return parent.sync_id if parent is not None else None




def item_fingerprint(item: Item) -> str:
    """What the sync compares to see whether an entry changed since the other devices last heard of it."""
    return _item_hash(item, _parent_sync_id(item))


def decode_payload(raw: str) -> dict | None:
    try:
        entry = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(entry, dict) or entry.get("v") != WIRE_VERSION:
        return None
    if not str(entry.get("instance") or "").strip():
        return None
    kind = str(entry.get("kind") or "chat")
    if kind == "items":
        if not str(entry.get("eventId") or "").strip():
            return None
        if not isinstance(entry.get("items"), list) or not entry["items"]:
            return None
        return entry
    if kind == "bundle":
        # The collected mail: several finished turns and the changed entries
        # travel together in one envelope.
        if not str(entry.get("eventId") or "").strip():
            return None
        captures = entry.get("captures")
        items = entry.get("items")
        if not isinstance(captures, list) and not isinstance(items, list):
            return None
        return entry
    if not str(entry.get("syncId") or "").strip():
        return None
    if not str(entry.get("mode") or "").strip():
        return None
    return entry


def _mode_from_wire(name: str) -> CaptureMode:
    return WIRE_TO_MODE.get(str(name), CaptureMode.CAPTURE)


# --- mail transport ---------------------------------------------------------


def _tls() -> ssl.SSLContext:
    return ssl.create_default_context()


def smtp_send(config: MailConfig, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = config.address
    message["To"] = config.address
    message["Subject"] = subject
    message["X-GUPPI-Sync"] = "1"
    message.set_content(body)

    if config.smtp_security == SSL:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            config.smtp_host, config.smtp_port, timeout=TIME_LIMIT, context=_tls()
        )
    else:
        client = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=TIME_LIMIT)
    try:
        if config.smtp_security == STARTTLS:
            client.starttls(context=_tls())
        client.login(config.address, config.password)
        try:
            client.send_message(message)
        except smtplib.SMTPRecipientsRefused as refused:
            # web.de answers a burst with 450 "mailbox unavailable" and smtplib
            # turns that into a recipient refusal. The mailbox is reachable over
            # IMAP, so the mail is filed into INBOX directly; every instance reads
            # that folder, not the Sent folder.
            log.warning("SMTP recipient deferred (%s); filing via IMAP APPEND", refused)
            try:
                imap_append(config, message.as_bytes())
            except Exception as fallback:
                raise refused from fallback
    finally:
        try:
            client.quit()
        except (smtplib.SMTPException, OSError):
            client.close()


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _imap_date(value: datetime) -> str:
    """IMAP wants English month names, independent of the machine's locale."""
    return f"{value.day:02d}-{MONTHS[value.month - 1]}-{value.year}"


def _read_body(raw: bytes) -> str:
    message = message_from_bytes(raw)
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() != "text/plain":
                continue
            data = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            return data.decode(charset, errors="replace")
        return ""
    data = message.get_payload(decode=True)
    if isinstance(data, bytes):
        charset = message.get_content_charset() or "utf-8"
        return data.decode(charset, errors="replace")
    return str(message.get_payload() or "")


def imap_append(config: MailConfig, raw: bytes) -> None:
    """File an already built message into INBOX over IMAP."""
    client = _imap_client(config)
    try:
        client.login(config.address, config.password)
        typ, data = client.append("INBOX", None, None, raw)
        if typ != "OK":
            raise RuntimeError(f"IMAP APPEND failed: {typ} {data!r}")
    finally:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def _imap_client(config: MailConfig) -> imaplib.IMAP4:
    if config.imap_security == SSL:
        client: imaplib.IMAP4 = imaplib.IMAP4_SSL(
            config.imap_host, config.imap_port, timeout=TIME_LIMIT, ssl_context=_tls()
        )
    else:
        client = imaplib.IMAP4(config.imap_host, config.imap_port, timeout=TIME_LIMIT)
        if config.imap_security == STARTTLS:
            try:
                client.starttls(ssl_context=_tls())
            except Exception:
                # The caller's try/finally starts after this returns: close here.
                try:
                    client.logout()
                except (imaplib.IMAP4.error, OSError):
                    pass
                raise
    return client


def imap_fetch(config: MailConfig, since: datetime, limit: int = 300) -> list[FetchedMail]:
    client = _imap_client(config)
    try:
        client.login(config.address, config.password)
        client.select("INBOX", readonly=False)
        typ, data = client.uid(
            "SEARCH", None, f'(SINCE {_imap_date(since)} SUBJECT "{SUBJECT_MARKER}")'
        )
        if typ != "OK" or not data or not data[0]:
            return []
        uids = data[0].split()[-limit:]
        messages: list[FetchedMail] = []
        for uid in reversed(uids):
            typ, fetched = client.uid("FETCH", uid, "(RFC822)")
            if typ != "OK":
                continue
            for item in fetched:
                if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes):
                    body = _read_body(item[1])
                    if body.strip():
                        messages.append(FetchedMail(uid.decode("ascii"), body))
                    break
            # Best effort: deduplication does not depend on the read flag.
            try:
                client.uid("STORE", uid, "+FLAGS", "(\\Seen)")
            except imaplib.IMAP4.error:
                pass
        return messages
    finally:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def imap_delete(config: MailConfig, uids: list[str]) -> None:
    """Remove imported sync mails from INBOX after their content is stored.

    UIDs rather than sequence numbers: the mailbox may change between the fetch
    and this call, and deleting the wrong message is not recoverable.
    """
    if not uids:
        return
    client = _imap_client(config)
    try:
        client.login(config.address, config.password)
        client.select("INBOX", readonly=False)
        unique = list(dict.fromkeys(uids))  # preserve order, drop repeats
        for uid in unique:
            typ, data = client.uid("STORE", uid, "+FLAGS", "(\\Deleted)")
            if typ != "OK":
                raise RuntimeError(f"IMAP STORE \\Deleted failed for {uid}: {data!r}")
        if b"UIDPLUS" in client.capabilities:
            # Expunge only what was just imported; a plain EXPUNGE would also
            # remove unrelated mails somebody else flagged deleted.
            client.uid("EXPUNGE", ",".join(unique))
        else:
            client.expunge()
    finally:
        try:
            client.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


# --- summary compatibility --------------------------------------------------

ANDROID_ONLY_KEYS = ("items", "commands", "skippedCommands", "savedItemId")


def summary_for_desktop(raw: str) -> dict:
    """Translate an Android summary into the shape the desktop bubble renders.

    The two apps store different summaries for the same turn: Android lists
    `items`/`commands`, the desktop `created`/`applied`. Imported entries are
    marked so the desktop does not offer Undo — the created items live in the
    origin device's database, not here.
    """
    try:
        incoming = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(incoming, dict):
        return {}
    android_sources = (
        "sources" in incoming
        and "answer" in incoming
        and "research_query" not in incoming  # the desktop's own research shape
    )
    if not any(key in incoming for key in ANDROID_ONLY_KEYS) and not android_sources:
        return incoming

    summary: dict = {}
    answer = incoming.get("answer")
    if answer:
        summary["answer"] = str(answer)
    sources = incoming.get("sources")
    if isinstance(sources, list) and sources:
        links = "\n".join(
            f"- [{source.get('title', '')}]({source.get('url', '')})"
            for source in sources
            if isinstance(source, dict)
        )
        if links:
            summary["answer"] = f"{summary.get('answer', '')}\n\n{links}".strip()

    items = incoming.get("items")
    if isinstance(items, list) and items:
        summary["created"] = [
            {
                "id": None,
                "type": str(item.get("type") or ""),
                "title": str(item.get("title") or ""),
            }
            for item in items
            if isinstance(item, dict)
        ]
        summary["imported"] = True

    commands = incoming.get("commands")
    if isinstance(commands, list) and commands:
        summary["applied"] = [
            {"action": str(command), "reason": str(command), "item_id": None}
            for command in commands
        ]
        summary["imported"] = True

    skipped = incoming.get("skippedCommands")
    if isinstance(skipped, int) and skipped > 0:
        summary["unresolved"] = [t("mail_sync.skipped_commands", n=skipped)]
        summary["imported"] = True

    return summary or incoming


# --- outbox -----------------------------------------------------------------


@dataclass(frozen=True)
class Outgoing:
    """What waits to leave the machine, collected for a single mail."""

    captures: list[dict]
    capture_ids: list[int]
    items: list[dict]
    item_ids: list[int]
    item_hashes: list[str]

    @property
    def count(self) -> int:
        return len(self.captures) + len(self.items)


def batch_size() -> int:
    """How many entries have to gather before they leave in one mail."""
    raw = str(settings.get("mail_sync_batch_size") or "").strip()
    try:
        value = int(raw)
    except ValueError:
        value = DEFAULT_BATCH_SIZE
    return max(1, value)


def collect_outgoing(limit_captures: int = 50, limit_items: int = 200) -> Outgoing:
    """Gather the finished turns and the changed entries for the next mail.

    Nothing is sent here — the collection is the outbox. The turns and the
    entries that changed travel in one mail; the entries that already
    travelled with a turn are left out, their mail would only repeat what the
    turn carries.
    """
    config_ = config()
    empty = Outgoing([], [], [], [], [])
    if not config_.is_complete:
        return empty

    with session() as s:
        all_items = list(s.scalars(select(Item).order_by(Item.id)).all())
        # A plan's parent link travels as the parent's sync id; the other side's row ids are its own.
        parents = {item.id: item.sync_id for item in all_items}
        rows = list(
            s.execute(
                select(Capture, ChatMessage)
                .outerjoin(ChatMessage, ChatMessage.capture_id == Capture.id)
                .where(
                    Capture.synced_at.is_(None),
                    Capture.status == CaptureStatus.DONE,
                )
                .order_by(Capture.id)
                .limit(limit_captures)
            ).all()
        )
        captures: list[dict] = []
        capture_ids: list[int] = []
        carried: set[int] = set()
        for capture, message in rows:
            if not capture.sync_id:
                continue
            items = list(
                s.scalars(
                    select(Item)
                    .where(Item.source_capture_id == capture.id)
                    .order_by(Item.id)
                ).all()
            )
            captures.append(
                payload(capture, message, config_.instance_id, items, parents)
            )
            capture_ids.append(capture.id)
            carried.update(item.id for item in items)

        changed: list[tuple[int, str, dict]] = []
        if settings.get("mail_sync_items_initialized") != "1":
            # First run: remember the state of the existing backlog instead of
            # sending every entry that was created before the sync existed.
            for item in all_items:
                item.sync_hash = _item_hash(item, parents.get(item.parent_id))
            settings.set("mail_sync_items_initialized", "1")
        else:
            for item in all_items:
                if not item.sync_id or item.id in carried:
                    continue
                if item.category == CALENDAR_CATEGORY or item.external_source in CALENDAR_SOURCES:
                    continue
                # Plans and their steps travel too: the phone shows the same planner (task 1799).
                hash_ = _item_hash(item, parents.get(item.parent_id))
                if item.sync_hash == hash_:
                    continue
                changed.append((item.id, hash_, _wire_item(item, parents.get(item.parent_id))))
                if len(changed) >= limit_items:
                    break

    return Outgoing(
        captures=captures,
        capture_ids=capture_ids,
        items=[snapshot for _id, _hash, snapshot in changed],
        item_ids=[item_id for item_id, _hash, _snapshot in changed],
        item_hashes=[hash_ for _id, hash_, _snapshot in changed],
    )


def sent_notice(count: int) -> str:
    """The short in-app notice after `count` entries went to the mailbox."""
    return t("mail.sent.one") if count == 1 else t("mail.sent.other", n=count)


def push_pending(limit: int = 50, force: bool = False) -> int:
    """Send what was collected — in one mail.

    The entries gather first: nothing leaves the machine before the threshold
    is reached. The sync routine may force the mail and send fewer entries
    than the threshold asks for. Returns how many entries travelled.
    """
    config_ = config()
    if not config_.is_complete:
        return 0

    outgoing = collect_outgoing(limit_captures=limit)
    if outgoing.count == 0:
        return 0
    if not force and outgoing.count < batch_size():
        # Not enough yet — the entries wait for the next turn or for the sync.
        return 0

    # One mail for the batch: a provider rate-limits a burst of dozens of
    # messages, and every one of them costs an SMTP connection.
    event = {
        "v": WIRE_VERSION,
        "kind": "bundle",
        "eventId": uuid.uuid4().hex,
        "instance": config_.instance_id,
        "createdAt": _millis(datetime.now()),
        "captures": outgoing.captures,
        "items": outgoing.items,
    }
    smtp_send(
        config_,
        f"{SUBJECT_MARKER} BUNDLE",
        encrypt(config_.secret, json.dumps(event, ensure_ascii=False)),
    )
    with session() as s:
        sent_at = datetime.now()
        for capture_id in outgoing.capture_ids:
            row = s.get(Capture, capture_id)
            if row is not None:
                row.synced_at = sent_at
        for item_id, hash_ in zip(outgoing.item_ids, outgoing.item_hashes):
            item = s.get(Item, item_id)
            if item is not None:
                item.sync_hash = hash_
        # The entries that travelled with a turn need no separate event. The state that was sent counts, not the
        # state now: a category changed while the mail was on its way is still to be sent (task 1787).
        for capture in outgoing.captures:
            for raw in capture["items"]:
                item = s.scalar(select(Item).where(Item.sync_id == raw["syncId"]))
                if item is not None:
                    item.sync_hash = _hash(raw)
    settings.set("mail_sync_last_activity", datetime.now().isoformat())
    return outgoing.count


# --- inbox ------------------------------------------------------------------


# What parsing a mail's data raises for content this app cannot store (a moment
# out of range, a value that is no number). Only these delete the mail: a
# KeyError, TypeError or AttributeError is a bug in this code, and a locked
# database file is no reason to throw a mail away either. Those stay on the
# server and are logged as errors. Parsers signal bad data with ValueError.
POISON_MAIL = (ValueError, OverflowError)


def pull_new(limit: int = 300) -> int:
    """Import entries from other instances. Returns how many were new."""
    config_ = config()
    if not config_.is_complete:
        return 0

    scan_started = datetime.now()
    last_scan = _parse_time(settings.get("mail_sync_last_scan"))
    since = (last_scan or (scan_started - timedelta(days=FIRST_SCAN_DAYS))) - SCAN_OVERLAP
    fetched = imap_fetch(config_, since, limit=limit)

    received = 0
    failed_to_decrypt = 0
    imported_uids: list[str] = []
    for mail in fetched:
        # Tests and old callers may still hand over a bare body; only a real
        # IMAP fetch carries the UID that makes deletion possible.
        uid, body = (mail.uid, mail.body) if isinstance(mail, FetchedMail) else (None, mail)
        try:
            entry = decode_payload(decrypt(config_.secret, body.strip()))
        except Exception:  # noqa: BLE001 — one bad mail must not abort the scan
            entry = None
        if entry is None:
            if body.strip().startswith("GUPPI1."):
                failed_to_decrypt += 1
            continue
        try:
            # Our own sent copy is already in this database; the others still have to read it.
            if entry["instance"] == config_.instance_id:
                if uid and _sent_at(entry) < scan_started - OWN_MAIL_KEEP:
                    imported_uids.append(uid)
                continue
            if str(entry.get("kind") or "chat") == "items":
                changed, handled = _apply_item_event(entry, scan_started)
                if changed:
                    received += 1
                if handled and uid:
                    imported_uids.append(uid)
                continue
            if str(entry.get("kind") or "chat") == "bundle":
                imported, handled = _import_bundle(entry, scan_started)
                received += imported
                if handled and uid:
                    imported_uids.append(uid)
                continue
            if _import_entry(entry, scan_started):
                received += 1
            # True means new, False means this sync id already existed. Either way
            # the content is in the local database and the mail has done its job.
            if uid:
                imported_uids.append(uid)
        except POISON_MAIL as error:
            # One mail with data this app cannot store (a moment out of range, a
            # field of the wrong type) must not stop the import for good: it
            # would be fetched and fail again at every scan. It counts as
            # handled, so it is deleted and the scan window moves on.
            log.warning("sync mail %s skipped: %s", uid or "?", error, exc_info=True)
            if uid:
                imported_uids.append(uid)
        except Exception:  # noqa: BLE001 — a bug must neither delete the mail nor abort the scan
            log.error("sync mail %s could not be imported and stays on the server", uid or "?", exc_info=True)

    if imported_uids:
        # A failed delete leaves the mail for the next scan, where deduplication
        # makes the repeat harmless. It must not turn a successful import into
        # a failed sync.
        try:
            imap_delete(config_, imported_uids)
        except Exception:  # noqa: BLE001
            log.warning("could not delete imported sync mails", exc_info=True)

    # Nothing decrypted but our envelope present: usually the shared secret
    # differs. The scan window is not advanced, so correcting it imports the
    # messages on the next run instead of losing them behind an empty result.
    if received == 0 and failed_to_decrypt:
        raise RuntimeError("mail_sync_decrypt_failed")

    settings.set("mail_sync_last_scan", scan_started.isoformat())
    if received:
        settings.set("mail_sync_last_activity", datetime.now().isoformat())
    return received


def _sent_at(entry: dict) -> datetime:
    """When a mail was written: a bundle or event names it; a mail without it counts as just written."""
    millis = entry.get("createdAt")
    if isinstance(millis, (int, float)) and millis > 0:
        try:
            return _datetime(int(millis))
        except POISON_MAIL:
            pass
    return datetime.now()


def _import_bundle(entry: dict, imported_at: datetime) -> tuple[int, bool]:
    """Store a bundle: its turns like single mails, its entries like an event.

    The turns carry their own entries; the separate list holds the entries
    that changed without a new turn. Returns ``(imported, handled)`` —
    ``handled`` means the mail has done its job and may be deleted.
    """
    event_id = str(entry.get("eventId") or "")
    if event_id in _seen_events():
        return 0, True
    imported = 0
    handled = False
    items = [raw for raw in (entry.get("items") or []) if isinstance(raw, dict)]
    for capture in entry.get("captures") or []:
        if isinstance(capture, dict) and capture.get("syncId"):
            handled = True
            if _import_entry(capture, imported_at):
                imported += 1
            else:
                items += _known_items(capture)
    if items:
        handled = True
        changed, _handled = _apply_item_event(
            {
                "eventId": event_id,
                "createdAt": entry.get("createdAt"),
                "items": items,
            },
            imported_at,
        )
        if changed:
            imported += 1
    elif handled and event_id:
        _remember_event(event_id)
    return imported, handled


def _known_items(capture: dict) -> list[dict]:
    """The entries of a turn that is here already, as far as they are here too and untouched since it came.

    A sender whose mail arrived although its connection broke sends the turn again, with its entries as they are by
    then: without this, a category changed in between was lost for good (task 1787). An entry deleted here stays so,
    and one changed here keeps its change, which travels back.
    """
    raws = [raw for raw in (capture.get("items") or []) if isinstance(raw, dict) and raw.get("syncId")]
    with session() as s:
        untouched = set(s.scalars(
            select(Item.sync_id)
            .join(Capture, Capture.id == Item.source_capture_id)
            .where(Capture.sync_id == str(capture["syncId"]), Item.updated_at <= Capture.processed_at)
        ))
    return [raw for raw in raws if str(raw["syncId"]) in untouched]


def _import_entry(entry: dict, imported_at: datetime) -> bool:
    sync_id = str(entry["syncId"])
    with session() as s:
        existing = s.scalar(select(Capture).where(Capture.sync_id == sync_id))
        if existing is not None:
            # A turn imported before item sync existed has the bubble but not the
            # entries. Repair it once; the flag keeps a later deletion deleted.
            if not existing.sync_items_imported:
                has_items = s.scalar(
                    select(Item.id).where(Item.source_capture_id == existing.id).limit(1)
                )
                if has_items is None:
                    _import_items(s, existing, entry, existing.created_at, imported_at)
                existing.sync_items_imported = True
                s.flush()
                _relink(s, existing.id)
            return False
        created_ms = entry.get("createdAt")
        created_at = (
            _datetime(int(created_ms))
            if isinstance(created_ms, (int, float)) and created_ms > 0
            else imported_at
        )
        capture = Capture(
            raw_text=str(entry.get("text") or ""),
            mode=_mode_from_wire(entry.get("mode", "")),
            status=CaptureStatus.DONE,
            created_at=created_at,
            processed_at=imported_at,
            sync_id=sync_id,
            synced_at=imported_at,
        )
        s.add(capture)
        s.flush()
        s.add(
            ChatMessage(
                capture_id=capture.id,
                summary_json=summary_for_desktop(str(entry.get("summary") or "{}")),
                created_at=created_at,
            )
        )
        _import_items(s, capture, entry, created_at, imported_at)
        capture.sync_items_imported = True
        s.flush()
        _relink(s, capture.id)
    return True


def _relink(s, capture_id: int) -> bool:
    """Point the bubble's entries at this database's ids (task 1638).

    A turn from another device names the sender's ids: the desktop's chat linked "Lot-Synchronisation korrigieren"
    to 1621, the phone's id, where it is 1613 here. An entry is linked right when it came from this turn; otherwise
    its sync id finds it, else type and title among the turn's own entries, else it links nothing.
    """
    message = s.scalar(select(ChatMessage).where(ChatMessage.capture_id == capture_id).limit(1))
    if message is None or not isinstance(message.summary_json, dict):
        return False
    created = message.summary_json.get("created")
    if not isinstance(created, list) or not created:
        return False
    own = list(s.scalars(select(Item).where(Item.source_capture_id == capture_id).order_by(Item.id)).all())
    own_ids = {item.id for item in own}
    taken = {entry.get("id") for entry in created if isinstance(entry, dict) and entry.get("id") in own_ids}
    changed = False
    relinked = []
    for entry in created:
        if not isinstance(entry, dict) or entry.get("id") in own_ids:
            relinked.append(entry)
            continue
        match = None
        sync_id = entry.get("syncId")
        if sync_id:
            match = s.scalar(select(Item).where(Item.sync_id == str(sync_id)).limit(1))
        if match is None:
            match = next(
                (item for item in own if item.id not in taken
                 and item.type.value == entry.get("type") and item.title == entry.get("title")),
                None,
            )
        new_id = match.id if match is not None else None
        if new_id is not None:
            taken.add(new_id)
        if new_id != entry.get("id"):
            changed = True
        relinked.append({**entry, "id": new_id})
    if changed:
        message.summary_json = {**message.summary_json, "created": relinked}
    return changed


def relink_imported_turns() -> int:
    """Repair the bubbles of turns imported before task 1638; how many changed. Idempotent, runs at start."""
    with session() as s:
        ids = s.scalars(select(Capture.id).where(Capture.sync_items_imported.is_(True))).all()
        return sum(1 for capture_id in ids if _relink(s, capture_id))


TYPE_MAP: dict[str, ItemType] = {}


def _item_type(name: str) -> ItemType | None:
    try:
        return ItemType(name)
    except ValueError:
        return TYPE_MAP.get(name)


def _priority(name: object) -> Priority | None:
    if not isinstance(name, str) or name in ("", "NONE"):
        return None
    try:
        return Priority(name)
    except ValueError:
        return None


def _plan_kind_value(name: object) -> PlanKind | None:
    if not isinstance(name, str) or not name:
        return None
    try:
        return PlanKind(name)
    except ValueError:
        return None


def _optional_datetime(value: object) -> datetime | None:
    if isinstance(value, (int, float)) and value > 0:
        try:
            return _datetime(int(value))
        except (ValueError, OverflowError):  # int(inf) is an OverflowError
            return None
    return None


def _apply_snapshot(
    s,
    raw: dict,
    existing: Item | None,
    capture_id: int | None,
    created_at: datetime,
    imported_at: datetime,
) -> Item | None:
    kind = _item_type(str(raw.get("type") or ""))
    title = str(raw.get("title") or "").strip()
    if kind is None or not title:
        return None
    notes = raw.get("notes")
    category = raw.get("category")
    tags = raw.get("tags")
    sync_id = str(raw.get("syncId") or "").strip() or (existing.sync_id if existing else uuid.uuid4().hex)
    if existing is not None:
        item = existing
        item.type = kind
        item.title = title
        item.notes = str(notes) if notes else None
        item.category = str(category) if category else None
        item.tags = [str(tag) for tag in tags] if isinstance(tags, list) else []
        previous_due = item.due_at
        item.due_at = _optional_datetime(raw.get("dueAt"))
        item.end_at = _optional_datetime(raw.get("endAt"))
        # A plan step's bar and a milestone's flag now travel too (the phone shows the same planner, task 1799).
        # Only when the keys are present: a snapshot from before plans travelled leaves a local plan alone.
        if "startAt" in raw:
            item.start_at = _optional_datetime(raw.get("startAt"))
        if "planKind" in raw:
            item.plan_kind = _plan_kind_value(raw.get("planKind"))
        if "isMilestone" in raw:
            item.is_milestone = bool(raw.get("isMilestone"))
        # An old snapshot knows no start: a step whose due date moved before its start keeps the length of its bar
        # (the planner's columns were local). With a start in the snapshot, that is exact.
        planner.normalize_span(item, previous_due=previous_due)
        item.priority = _priority(raw.get("priority"))
        item.recurrence = str(raw.get("recurrence")) if raw.get("recurrence") else None
        item.recurrence_exceptions = [str(value) for value in (raw.get("recurrenceExceptions") or [])]
        item.done = bool(raw.get("done"))
        item.done_at = _optional_datetime(raw.get("doneAt"))
        item.archived_at = _optional_datetime(raw.get("archivedAt"))
        item.all_day = bool(raw.get("allDay"))
        if item.source_capture_id is None:
            item.source_capture_id = capture_id
        item.sync_id = sync_id
        item.updated_at = imported_at
        _take_summary(item, raw, imported_at)
        return item

    item = Item(
        type=kind,
        title=title,
        notes=str(notes) if notes else None,
        category=str(category) if category else None,
        tags=[str(tag) for tag in tags] if isinstance(tags, list) else [],
        due_at=_optional_datetime(raw.get("dueAt")),
        end_at=_optional_datetime(raw.get("endAt")),
        priority=_priority(raw.get("priority")),
        recurrence=str(raw.get("recurrence")) if raw.get("recurrence") else None,
        recurrence_exceptions=[str(value) for value in (raw.get("recurrenceExceptions") or [])],
        done=bool(raw.get("done")),
        done_at=_optional_datetime(raw.get("doneAt")),
        archived_at=_optional_datetime(raw.get("archivedAt")),
        all_day=bool(raw.get("allDay")),
        start_at=_optional_datetime(raw.get("startAt")) if "startAt" in raw else None,
        plan_kind=_plan_kind_value(raw.get("planKind")) if "planKind" in raw else None,
        is_milestone=bool(raw.get("isMilestone")) if "isMilestone" in raw else False,
        source_capture_id=capture_id,
        created_at=_optional_datetime(raw.get("createdAt")) or created_at,
        updated_at=imported_at,
        sync_id=sync_id,
    )
    s.add(item)
    s.flush()
    _take_summary(item, raw, imported_at)
    return item


def _link_plan_parents(s, raws: list) -> None:
    """Resolve a step's plan parent from the sync id the wire carries, once every snapshot is in.

    A snapshot without the key is from before plans travelled: it leaves the local link alone. An empty value means
    the sender has no parent for it (detached); a value whose parent has not arrived yet leaves the local link, so a
    later mail can still complete it.
    """
    for raw in raws:
        if not isinstance(raw, dict) or "parentSyncId" not in raw:
            continue
        sync_id = str(raw.get("syncId") or "").strip()
        if not sync_id:
            continue
        child = s.scalar(select(Item).where(Item.sync_id == sync_id))
        if child is None:
            continue
        parent_sync = str(raw.get("parentSyncId") or "").strip()
        if not parent_sync:
            child.parent_id = None
            continue
        parent = s.scalar(select(Item).where(Item.sync_id == parent_sync))
        if parent is not None and parent.id != child.id:
            child.parent_id = parent.id


def _stamp_sync_hashes(s, raws: list) -> None:
    """Write the local fingerprint of the state just applied, after the parent link stands.

    A field this app cannot store (a category it does not know) must not make the next sync send it straight back.
    """
    for raw in raws:
        if not isinstance(raw, dict):
            continue
        sync_id = str(raw.get("syncId") or "").strip()
        if not sync_id:
            continue
        item = s.scalar(select(Item).where(Item.sync_id == sync_id))
        if item is not None:
            item.sync_hash = _item_hash(item, _parent_sync_id(item, s))


def _take_summary(item: Item, raw: dict, imported_at: datetime) -> None:
    """A summary that came along is the summary of the text that came with it.

    None came: a local summary that still fits stays. One that no longer fits is not written here at once — the
    device the text was written on does that, and its summary follows with the next sync ("keine doppelte
    zusammenfassung", the user, 2026-12-04). Stamped as tried now, the note is no fresh one here; should the other
    summary never come, the desktop's backlog still finds it (the hash does not fit).
    """
    from guppi.services import summaries

    summary = raw.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        if summaries.wanted(item) and item.summary_hash != summaries._hash(item):
            item.summary_at = imported_at
        return

    item.summary = summaries.narrow(summary) or None
    item.summary_hash = summaries._hash(item) if item.summary else None
    item.summary_at = imported_at


def _import_items(
    s,
    capture: Capture,
    entry: dict,
    created_at: datetime,
    imported_at: datetime,
) -> None:
    """Create or update the entries the imported turn reported.

    Payloads from before item sync existed have no snapshots — their summary lists
    type and title (Android `items`, desktop `created`), which is enough for the
    minimal entry instead of leaving the lists empty while the chat shows the turn.
    """
    raw_items = entry.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        try:
            summary = json.loads(str(entry.get("summary") or "{}"))
        except (TypeError, ValueError):
            summary = {}
        if isinstance(summary, dict):
            raw_items = summary.get("items") or summary.get("created") or []
        else:
            raw_items = []
    if not isinstance(raw_items, list):
        return

    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        # Calendar mirrors belong to the local .ics subscription, not to mail.
        if str(raw.get("category") or "") == CALENDAR_CATEGORY:
            continue
        sync_id = str(raw.get("syncId") or "").strip()
        existing = (
            s.scalar(select(Item).where(Item.sync_id == sync_id))
            if sync_id
            else None
        )
        _apply_snapshot(s, raw, existing, capture.id, created_at, imported_at)

    _link_plan_parents(s, raw_items)
    _stamp_sync_hashes(s, raw_items)


def _apply_item_event(entry: dict, imported_at: datetime) -> tuple[bool, bool]:
    """Apply a change event to the local entry.

    Returns ``(changed, handled)``. ``handled`` means the mail can be deleted:
    the event was already seen, its snapshots were already in the database, or
    at least one snapshot was valid and applied. A malformed event is left in
    the mailbox instead of being thrown away.
    """
    event_id = str(entry.get("eventId") or "")
    if event_id and event_id in _seen_events():
        return False, True
    event_ms = entry.get("createdAt")
    event_at = (
        _datetime(int(event_ms))
        if isinstance(event_ms, (int, float)) and event_ms > 0
        else imported_at
    )
    applied = False
    handled = False
    with session() as s:
        raws = entry.get("items") or []
        for raw in raws:
            if not isinstance(raw, dict):
                continue
            # Ignore calendar mirrors from older senders; the feed is local.
            if str(raw.get("category") or "") == CALENDAR_CATEGORY:
                handled = True
                continue
            sync_id = str(raw.get("syncId") or "").strip()
            if not sync_id:
                continue
            existing = s.scalar(select(Item).where(Item.sync_id == sync_id))
            if existing is not None and existing.sync_hash == _hash(raw):
                handled = True
                continue
            was_done = bool(existing.done) if existing is not None else False
            item = _apply_snapshot(
                s,
                raw,
                existing,
                existing.source_capture_id if existing is not None else None,
                event_at,
                imported_at,
            )
            if item is None:
                continue
            applied = True
            handled = True
            # A completion is already the "done" line of the history; a rename,
            # reschedule or archive leaves no trace there and needs its own.
            if existing is not None and not (item.done and not was_done):
                s.add(ItemEvent(at=imported_at, kind="changed", title=item.title, item_id=item.id))
        _link_plan_parents(s, raws)
        _stamp_sync_hashes(s, raws)
    if event_id:
        _remember_event(event_id)
    return applied, handled


def _seen_events() -> set[str]:
    return set((settings.get("mail_sync_seen_events") or "").splitlines())


def _remember_event(event_id: str) -> None:
    """Remember an applied event id, so a duplicate delivery cannot apply it twice."""
    seen = [line for line in (settings.get("mail_sync_seen_events") or "").splitlines() if line]
    if event_id not in seen:
        seen.append(event_id)
    settings.set("mail_sync_seen_events", "\n".join(seen[-1000:]))


# --- the run ----------------------------------------------------------------


@dataclass(frozen=True)
class SyncReport:
    sent: int = 0
    received: int = 0
    error: str = ""
    # A first failure that reached nothing at all: no history line, no notice, another try in a minute (E127).
    quiet: bool = False


def _parse_time(raw: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(raw or "")
    except ValueError:
        return None


def run(now: datetime | None = None) -> SyncReport:
    """Send the outbox and import remote entries. Never raises."""
    config_ = config()
    if not config_.enabled:
        return SyncReport()
    if not config_.is_complete:
        settings.set("mail_sync_last_error", "mail_sync_incomplete")
        return SyncReport(error="mail_sync_incomplete")
    now = now or datetime.now()

    sent = 0
    received = 0
    errors: list[str] = []
    offline: list[bool] = []
    # Both directions are attempted independently: a provider that refuses SMTP
    # must not also block the import of entries from the other instances.
    try:
        # The sync routine forces the mail: what has gathered travels now,
        # even when the threshold is not reached yet.
        sent = push_pending(force=True)
    except Exception as error:  # noqa: BLE001 — the report carries every failure
        log.warning("mail sync send failed", exc_info=True)
        errors.append(str(error) or type(error).__name__)
        offline.append(sync_retry.is_offline(error))
    try:
        received = pull_new()
    except Exception as error:  # noqa: BLE001
        log.warning("mail sync receive failed", exc_info=True)
        errors.append(str(error) or type(error).__name__)
        offline.append(sync_retry.is_offline(error))

    message = "; ".join(dict.fromkeys(errors))
    # Nothing reached: every attempt that failed failed offline, and none got through.
    quiet = sync_retry.quiet_failure("mail", bool(offline) and all(offline) and not sent, now)
    settings.set("mail_sync_last_error", message)
    settings.set("mail_sync_last_sync", now.isoformat())
    if not message:
        # A clean run is the newest thing the card can honestly report, even
        # when it moved nothing.
        settings.set("mail_sync_last_activity", now.isoformat())
    if message and not quiet:
        activity.record("sync_mail", t("activity.mail.failed", error=message))
    elif sent or received:
        activity.record("sync_mail", t("activity.mail", sent=sent, received=received))
    return SyncReport(sent=sent, received=received, error=message, quiet=quiet)


def is_due(now: datetime | None = None) -> bool:
    """True when the next periodic run is owed."""
    if not config().is_complete:
        return False
    now = now or datetime.now()
    last = _parse_time(settings.get("mail_sync_last_sync"))
    return last is None or now - last >= SYNC_INTERVAL or sync_retry.retry_due("mail", now)
