"""Background outbox worker (§5): processes PENDING captures one at a time.

Rules from lesson learned #1: a permanently failing capture must never block
the queue (it goes to FAILED immediately, manual retry only), and worker
crashes must not leave captures stuck in PROCESSING (reset at startup).
Inference runs in a thread so the UI event loop never blocks.

Only one process may do this at a time — see mindunload/worker_lock.py. A
second instance (GUI and TUI open together) idles until the holder exits and
then takes over, so the queue is never processed twice and never orphaned.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from datetime import datetime
from typing import Awaitable, Callable

from sqlalchemy import select

from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from mindunload.llm.client import LlmClient, SchemaValidationFailed
from mindunload.pipeline import Pipeline
from mindunload.services import stream
from mindunload.worker_lock import WorkerLock

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 1.0

# How often an idle instance re-checks whether the lock holder is gone. Long
# enough not to spin, short enough that closing the GUI hands the queue to an
# open TUI while the user is still looking at it.
LOCK_RETRY_SECONDS = 5.0


def reset_stale() -> int:
    """Captures left in PROCESSING by a crash go back to PENDING. Call at startup."""
    with session() as s:
        stale = list(s.scalars(select(Capture).where(Capture.status == CaptureStatus.PROCESSING)).all())
        for capture in stale:
            capture.status = CaptureStatus.PENDING
        return len(stale)


def _claim_next() -> Capture | None:
    with session() as s:
        capture = s.scalars(
            select(Capture).where(Capture.status == CaptureStatus.PENDING).order_by(Capture.id).limit(1)
        ).first()
        if capture is None:
            return None
        capture.status = CaptureStatus.PROCESSING
        capture.attempts += 1
        return capture


def process_one(client: LlmClient) -> bool:
    """Process the next pending capture. Returns True if one was processed."""
    capture = _claim_next()
    if capture is None:
        return False
    try:
        # Tokens of the visible answer go into the live buffer for this capture;
        # the chat views read it while the status is still PROCESSING.
        pipeline = Pipeline(client, on_token=stream.collector(capture.id))
        if capture.mode == CaptureMode.ASK:
            summary = pipeline.process_ask(capture.raw_text)
        elif capture.mode == CaptureMode.REVIEW:
            summary = pipeline.process_review(capture.raw_text)
        elif capture.mode == CaptureMode.RESEARCH:
            summary = pipeline.process_research(capture.raw_text)
        elif capture.mode == CaptureMode.MEETING:
            # Produces a draft for the user to accept — it writes nothing.
            summary = pipeline.process_meeting(capture.raw_text)
        else:
            summary = pipeline.process(capture.raw_text, capture_id=capture.id)
        with session() as s:
            s.add(ChatMessage(capture_id=capture.id, summary_json=summary))
            row = s.get(Capture, capture.id)
            row.status = CaptureStatus.DONE
            row.processed_at = datetime.now()
    except (SchemaValidationFailed, Exception) as e:  # noqa: BLE001 — any failure must surface, not block
        log.error("capture %s failed: %s", capture.id, traceback.format_exc())
        with session() as s:
            row = s.get(Capture, capture.id)
            row.status = CaptureStatus.FAILED
            row.error_message = f"{type(e).__name__}: {e}"
            row.processed_at = datetime.now()
    finally:
        # The answer is in the DB (or the capture failed) — the live buffer has
        # done its job and must not outlive the capture.
        stream.finish(capture.id)
    return True


async def run(
    client: LlmClient,
    on_processed: Callable[[], Awaitable[None]] | None = None,
    lock: WorkerLock | None = None,
    on_active: Callable[[bool], Awaitable[None]] | None = None,
) -> None:
    """Worker loop, runs for the lifetime of the app.

    Processes only while holding the outbox lock; otherwise it retries
    acquiring it and reports the state change through on_active, so the UI can
    say why nothing is being processed.
    """
    lock = lock if lock is not None else WorkerLock()
    active: bool | None = None
    try:
        while True:
            if not lock.acquire():
                if active is not False:
                    active = False
                    log.info("outbox lock held by another instance; idling")
                    if on_active is not None:
                        await on_active(False)
                await asyncio.sleep(LOCK_RETRY_SECONDS)
                continue

            if active is not True:
                active = True
                # Only the lock holder may do this: another instance's rows are
                # legitimately in PROCESSING and must not be reset underneath it.
                reset_stale()
                if on_active is not None:
                    await on_active(True)

            try:
                processed = await asyncio.to_thread(process_one, client)
            except Exception:  # pragma: no cover — loop must survive anything
                log.exception("worker iteration crashed")
                processed = False
            if processed and on_processed is not None:
                await on_processed()
            if not processed:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
    finally:
        lock.release()
