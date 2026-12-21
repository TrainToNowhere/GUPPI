"""A pull that found no network is retried quietly, every minute, for five minutes.

The app starts with the desktop session, and on three mornings in a row
(2026-11-27 … 29) its first calendar and Jira pull ran 8–58 seconds before
NetworkManager reported the network up. Each time the history said "could not
be read", a notice said so too, and the entries stayed at last night's state for
the full interval. That failure is no news (journal E127).

So a failure in which *nothing* could be reached is quiet and due again after
RETRY: no history line, no notice — as long as the run of such failures is
younger than GRACE. The first one past it is reported as before and waits the
normal interval. Anything that a minute does not cure — a wrong address, a
refused login, a broken file — is never quiet.

One quiet retry was not enough (E186): on 08.12. the network stood two minutes
after the app's first pull, and the retry a minute later was reported. Boot to
network took up to 296 s on 15 boots (27.11.–09.12.), the app starts after boot.
"""

from __future__ import annotations

import errno
import socket
import ssl
from datetime import datetime, timedelta

import requests

from guppi.services import settings

RETRY = timedelta(minutes=1)
GRACE = timedelta(minutes=5)
# A run of failures older than this is over: the app may have stopped while the
# network was gone, and the next morning's late network is news to nobody.
STALE = timedelta(hours=1)

# What "the network is not there" looks like: no route, no name, no answer in
# time — to requests (calendar, Jira) and to the sockets under imaplib/smtplib
# (chat sync, 2026-12-04). An HTTP status or a server's NO is an answer, so it is
# no network question.
OFFLINE_ERRORS = (requests.ConnectionError, requests.Timeout, socket.gaierror, TimeoutError, ConnectionError)
OFFLINE_ERRNOS = {errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN}
# requests files a refused certificate under ConnectionError too, but a minute
# cures no certificate (review of E127).
NOT_OFFLINE = (requests.exceptions.SSLError, ssl.SSLError)


def is_offline(error: BaseException) -> bool:
    if isinstance(error, NOT_OFFLINE):
        return False
    return isinstance(error, OFFLINE_ERRORS) or (isinstance(error, OSError) and error.errno in OFFLINE_ERRNOS)


def quiet_failure(name: str, offline: bool, now: datetime) -> bool:
    """Note how a pull went; True when this failure should stay quiet.

    `offline` is True only when the pull reached nothing at all. Every other
    outcome — success, a different error — ends a run of quiet failures.
    """
    key = f"{name}_offline_since"
    retry_key = f"{name}_retry_at"
    if not offline:
        if settings.get(key) or settings.get(retry_key):  # most pulls have nothing to clear
            settings.set(key, "")
            settings.set(retry_key, "")
        return False
    since = _moment(settings.get(key))
    if since is None or now - since >= STALE:
        settings.set(key, now.isoformat())
        since = now
    if now - since >= GRACE:
        settings.set(retry_key, "")
        return False  # minutes without any network: no longer a late network
    settings.set(retry_key, (now + RETRY).isoformat())
    return True


def _moment(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value or "")
    except ValueError:
        return None


def retry_due(name: str, now: datetime) -> bool:
    """Is a quiet retry waiting and its minute over?"""
    at = _moment(settings.get(f"{name}_retry_at"))
    return at is not None and now >= at
