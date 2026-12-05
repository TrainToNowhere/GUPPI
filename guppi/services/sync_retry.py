"""A pull that found no network gets one quiet retry a minute later.

The app starts with the desktop session, and on three mornings in a row
(2026-11-27 … 29) its first calendar and Jira pull ran 8–58 seconds before
NetworkManager reported the network up. Each time the history said "could not
be read", a notice said so too, and the entries stayed at last night's state for
the full interval. That failure is no news (journal E127).

So the first failure in which *nothing* could be reached is quiet and due again
after RETRY: no history line, no notice. A second one in a row is reported as
before and waits the normal interval. Anything that a minute does not cure — a
wrong address, a refused login, a broken file — is never quiet.
"""

from __future__ import annotations

import errno
import socket
import ssl
from datetime import datetime, timedelta

import requests

from guppi.services import settings

RETRY = timedelta(minutes=1)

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
    if settings.get(key):
        settings.set(retry_key, "")
        return False  # the second in a row: no longer a late network
    settings.set(key, now.isoformat())
    settings.set(retry_key, (now + RETRY).isoformat())
    return True


def retry_due(name: str, now: datetime) -> bool:
    """Is a quiet retry waiting and its minute over?"""
    try:
        at = datetime.fromisoformat(settings.get(f"{name}_retry_at") or "")
    except ValueError:
        return False
    return now >= at
