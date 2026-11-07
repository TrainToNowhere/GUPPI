"""Live token buffers for answers that are still being generated.

The pipeline runs in the worker thread and writes its result to the DB only
when it is finished, so on the target-class CPU a long answer sits behind
"wird verarbeitet …" for a minute with nothing to look at. Streamed tokens land
here instead, keyed by capture, and the chat views poll the buffer while a
capture is PROCESSING.

In-memory on purpose: half an answer has no value after a restart, and only the
instance holding the outbox lock produces one — a second instance simply shows
no live text and gets the finished answer from the DB like before.
"""

from __future__ import annotations

import threading
from typing import Callable

_lock = threading.Lock()
_buffers: dict[int, str] = {}


def collector(capture_id: int) -> Callable[[str], None]:
    """Register a capture as streaming and return its token sink.

    The sink is called from the worker thread, once per chunk, so it does
    nothing but append — the UI reads at its own pace.
    """
    with _lock:
        _buffers[capture_id] = ""

    def append(chunk: str) -> None:
        with _lock:
            if capture_id in _buffers:
                _buffers[capture_id] += chunk

    return append


def publish(capture_id: int, text: str) -> None:
    """Replace what the buffer holds, opening it if needed.

    For a producer that re-renders its whole output on every step — a
    transcript that grows turn by turn cannot be appended to, because a later
    segment can belong *before* an earlier one once two channels are merged.
    """
    with _lock:
        _buffers[capture_id] = text


def get(capture_id: int) -> str:
    """Text streamed so far; empty once the capture is finished or unknown."""
    with _lock:
        return _buffers.get(capture_id, "")


def active() -> tuple[int, str] | None:
    """The capture currently being answered and its text so far, if any.

    At most one is ever live — the worker processes captures one at a time —
    and the views need this because a capture moves from PENDING to PROCESSING
    without any event they could hook into.
    """
    with _lock:
        for capture_id in reversed(_buffers):
            return capture_id, _buffers[capture_id]
        return None


def finish(capture_id: int) -> None:
    with _lock:
        _buffers.pop(capture_id, None)
