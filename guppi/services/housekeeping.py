"""Media that has served its purpose — and the folder it was filling.

A recording is the evidence behind a transcript, and a screenshot the evidence
behind a line of it: the words are what gets read again, the file is what proves
them. Keeping that evidence forever is the wrong default, and on this machine it
had grown to 652 MB of audio and pictures nobody would ever open a second time.

So a file lives one day. After that the audio and the screen pictures of a
capture are deleted; the capture, its transcript and its items stay. A day is
long enough to check what was said yesterday and short enough that the folder
stops growing.

Deleting is the one thing here that cannot be undone, so it is done narrowly:

* only files this app wrote (a `.wav` recording, a `-screen-<n>.png` picture and
  its `-screen.json` sidecar), matched by name, never "everything old";
* only captures that are finished (a 30-hour-old recording that is still being
  transcribed is not old, it is busy);
* and only files nothing points at any more.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from guppi import paths
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureStatus
from guppi.i18n import t
from guppi.services import capture as capture_service
from guppi.services import settings

log = logging.getLogger(__name__)

MEDIA_MAX_AGE = timedelta(hours=24)
# How often the folder is looked at. An hour is arbitrary but small: a file that
# just crossed the line can wait; nothing else in the app cares.
SWEEP_INTERVAL_SECONDS = 3600
LAST_SWEEP_KEY = "media_sweep_last"

AUDIO_SUFFIXES = (".wav", ".webm", ".m4a", ".mp3", ".flac", ".ogg")
_SCREEN = re.compile(r"-screen(-\d+)?\.(png|json)$")
# Still being recorded or still being heard: old by the clock, not by meaning.
BUSY = (CaptureStatus.PENDING, CaptureStatus.TRANSCRIBING, CaptureStatus.PROCESSING)


def is_media(path: Path) -> bool:
    """Whether this app could have written the file — the gate before deleting."""
    if path.suffix.lower() in AUDIO_SUFFIXES:
        return True
    return bool(_SCREEN.search(path.name))


def removed_notice(count: int) -> str:
    """The short in-app notice after `count` old media files were deleted."""
    return t("media.removed.one") if count == 1 else t("media.removed.other", n=count)


def sweep(now: datetime | None = None) -> int:
    """Delete the media of everything older than a day. Returns the file count."""
    now = now or datetime.now()
    cutoff = now - MEDIA_MAX_AGE
    forgotten, files = forget_captures(cutoff)
    leftovers = forget_orphans(cutoff)
    settings.set(LAST_SWEEP_KEY, now.isoformat(timespec="seconds"))
    if forgotten or leftovers:
        log.info(
            "removed the media of %s captures and %s leftover files", forgotten, leftovers
        )
    return files + leftovers


def is_due(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    last = settings.get(LAST_SWEEP_KEY)
    if not last:
        return True  # never swept: the folder has been waiting
    try:
        when = datetime.fromisoformat(last)
    except ValueError:
        return True
    return (now - when).total_seconds() >= SWEEP_INTERVAL_SECONDS


def forget_captures(cutoff: datetime) -> tuple[int, int]:
    """Clear the media of finished captures older than `cutoff`.

    Returns (captures touched, files removed). The captures themselves stay:
    the transcript is the part that is read again, and the items it produced are
    the user's own entries.
    """
    with session() as s:
        ids = list(
            s.scalars(
                select(Capture.id).where(
                    Capture.created_at <= cutoff,
                    Capture.status.not_in(BUSY),
                )
            ).all()
        )
    touched = files = 0
    for capture_id in ids:
        removed = capture_service.forget_media(capture_id)
        if removed:
            touched += 1
            files += removed
    return touched, files


def forget_orphans(cutoff: datetime) -> int:
    """Files with nothing left to play them.

    A capture deleted by hand, a picture of a meeting whose audio was cleared, a
    sidecar whose pictures are gone: without this the folder keeps growing after
    the rows are gone.
    """
    with session() as s:
        referenced = {
            row for row in s.scalars(select(Capture.audio_path)).all() if row is not None
        }
    removed = 0
    folder = paths.recordings_dir()
    try:
        entries = sorted(folder.iterdir())
    except OSError:  # folder gone: nothing to do, nothing to report
        return 0
    for path in entries:
        if not path.is_file() or not is_media(path):
            continue
        if str(path) in referenced:
            continue
        try:
            older = datetime.fromtimestamp(path.stat().st_mtime) <= cutoff
        except OSError:
            continue
        if older and _unlink(path):
            removed += 1
    return removed


def _unlink(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
        return True
    except PermissionError:  # noqa: PERF203 — a locked file must not stop the sweep
        log.warning("could not remove %s", path, exc_info=True)
        return False
