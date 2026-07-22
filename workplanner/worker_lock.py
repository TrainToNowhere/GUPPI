"""Advisory lock that makes exactly one process the outbox worker.

Both frontends poll the same `captures` table. Without a lock, two running
instances each claim rows through worker._claim_next(), and — worse — each
would run reset_stale() and hand rows the *other* one is currently processing
back to PENDING.

The lock is an OS file lock, not a PID file: it is held by the open file
description and released by the kernel when the process dies, so a crash
cannot leave a stale lock behind that a user has to clean up by hand.

Acquisition is always non-blocking. A process that does not get the lock keeps
running normally — it just does not process the queue, and takes over on its
own once the holder exits (see worker.run).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from workplanner.paths import data_dir

log = logging.getLogger(__name__)

LOCK_FILENAME = "worker.lock"

try:  # POSIX
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)

except ImportError:  # Windows
    import msvcrt

    def _try_lock(fd: int) -> bool:
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _unlock(fd: int) -> None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:  # pragma: no cover — already gone
            pass


class WorkerLock:
    """Non-reentrant, non-blocking. One instance per process."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else data_dir() / LOCK_FILENAME
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self) -> bool:
        """True if this process may run the worker now."""
        if self.held:
            return True
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
        if not _try_lock(fd):
            os.close(fd)
            return False
        self._fd = fd
        # Informational only — nothing reads it back; the lock itself is the fd.
        try:
            os.truncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode())
        except OSError:  # pragma: no cover — a full disk must not break locking
            log.debug("could not write pid into %s", self.path)
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            _unlock(self._fd)
        finally:
            os.close(self._fd)
            self._fd = None

    def __enter__(self) -> "WorkerLock":
        self.acquire()
        return self

    def __exit__(self, *exc_info) -> None:
        self.release()
