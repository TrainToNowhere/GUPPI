"""Background outbox worker (§5): processes PENDING captures one at a time.

Rules from lesson learned #1: a permanently failing capture must never block
the queue (it goes to FAILED immediately, manual retry only), and worker
crashes must not leave captures stuck in PROCESSING (reset at startup).
Inference runs in a thread so the UI event loop never blocks.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from datetime import datetime
from typing import Awaitable, Callable

from sqlalchemy import select

from workplanner.db.engine import session
from workplanner.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from workplanner.llm.client import LlmClient, SchemaValidationFailed
from workplanner.pipeline import Pipeline

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 1.0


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
        pipeline = Pipeline(client)
        if capture.mode == CaptureMode.ASK:
            summary = pipeline.process_ask(capture.raw_text)
        elif capture.mode == CaptureMode.REVIEW:
            summary = pipeline.process_review(capture.raw_text)
        elif capture.mode == CaptureMode.RESEARCH:
            summary = pipeline.process_research(capture.raw_text)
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
    return True


async def run(client: LlmClient, on_processed: Callable[[], Awaitable[None]] | None = None) -> None:
    """Worker loop, runs for the lifetime of the app."""
    reset_stale()
    while True:
        try:
            processed = await asyncio.to_thread(process_one, client)
        except Exception:  # pragma: no cover — loop must survive anything
            log.exception("worker iteration crashed")
            processed = False
        if processed and on_processed is not None:
            await on_processed()
        if not processed:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)
