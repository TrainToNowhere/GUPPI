"""Background outbox worker (§5): processes PENDING captures one at a time.

Rules from lesson learned #1: a permanently failing capture must never block
the queue (it goes to FAILED immediately, manual retry only), and worker
crashes must not leave captures stuck in PROCESSING (reset at startup).
A model server that is not there is no such failure: the capture waits for it
(EngineWaiting), unless part of it was already written.
Inference runs in a thread so the UI event loop never blocks.

Only one process may do this at a time — see guppi/worker_lock.py. A
second instance (the app started twice by accident) idles until the holder
exits and then takes over, so the queue is never processed twice and never
orphaned.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from datetime import datetime, timedelta
from typing import Awaitable, Callable

from sqlalchemy import select

from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, DraftStatus, Item, PlanDraft
from guppi.llm.client import LlmClient, SchemaValidationFailed
from guppi.llm.openrouter import EngineUnreachable
from guppi.pipeline import Pipeline
from guppi.services import capture as capture_service
from guppi.services import plan_draft
from guppi.services import meeting as meeting_service
from guppi.services import stream
from guppi.services import focus, plan_request, shopping_from, tasklist
from guppi.worker_lock import WorkerLock

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 1.0

# How often an idle instance re-checks whether the lock holder is gone. Long
# enough not to spin, short enough that a restart hands the queue over while the
# user is still looking at it.
LOCK_RETRY_SECONDS = 5.0

# While the model server is not there, the queue waits: 5 s, then longer, at
# most a minute between tries — a restarted server is noticed within a minute.
ENGINE_WAIT_FIRST_SECONDS = 5
ENGINE_WAIT_MAX_SECONDS = 60
# A capture that has waited this long stops waiting and fails as before: a
# server that answers 503 to this one request for half a day will not change its
# mind, and the queue behind it has waited long enough (review of E79).
ENGINE_WAIT_LIMIT = timedelta(hours=12)
# When each capture began to wait, counted in this process. Not its birth: an
# old capture retried by hand against a server still loading would fail at once
# (capture 164, 2026-12-03). A restart of the app starts the wait anew.
_waiting_since: dict[int, datetime] = {}


class EngineWaiting(Exception):
    """The next capture waits for its model server; it is back in PENDING."""


def engine_wait_seconds(streak: int) -> int:
    """Seconds to wait after the streak-th unreachable try in a row."""
    return min(ENGINE_WAIT_FIRST_SECONDS * 2 ** (streak - 1), ENGINE_WAIT_MAX_SECONDS)


def _unreachable(error: Exception) -> bool:
    # The HTTP clients (colibri, the cloud) raise EngineUnreachable; a builtin
    # ConnectionError from anywhere below means the same.
    return isinstance(error, (EngineUnreachable, ConnectionError))


def _wrote(started: datetime) -> bool:
    """_wrote_since, and a check that cannot be made counts as written: the
    capture then fails as before instead of being left in PROCESSING."""
    try:
        return _wrote_since(started)
    except Exception:  # noqa: BLE001 — see above
        log.exception("could not check what the capture wrote")
        return True


def _wrote_since(started: datetime) -> bool:
    """Whether any entry was created or changed since the try began.

    Coarse on purpose: a sync or a click in the meantime counts too, and then
    the capture fails as before and the user decides. Waiting is only safe
    when a second run cannot write anything twice.
    """
    with session() as s:
        return (
            s.scalars(
                select(Item.id)
                .where((Item.created_at >= started) | (Item.updated_at >= started))
                .limit(1)
            ).first()
            is not None
        )


def reset_stale() -> int:
    """Clean up after a crash. Call at startup.

    A capture left in PROCESSING goes back to PENDING — the model's work can
    simply be run again. One left in TRANSCRIBING cannot: the recording is on
    disk and the words were never written, so it is marked failed with a reason
    the user can act on (the recording still plays, nothing is lost).
    """
    with session() as s:
        stale = list(s.scalars(select(Capture).where(Capture.status == CaptureStatus.PROCESSING)).all())
        for capture in stale:
            capture.status = CaptureStatus.PENDING
            # A reason from an earlier wait is no longer known to hold.
            capture.error_message = None
        interrupted = list(
            s.scalars(select(Capture).where(Capture.status == CaptureStatus.TRANSCRIBING)).all()
        )
        for capture in interrupted:
            capture.status = CaptureStatus.FAILED
            capture.error_message = "transcription was interrupted"
            capture.processed_at = datetime.now()
        # A draft is rerunnable like a capture: nothing is written until it is done.
        drafts = list(s.scalars(select(PlanDraft).where(PlanDraft.status == DraftStatus.RUNNING)).all())
        for draft in drafts:
            draft.status = DraftStatus.PENDING
        return len(stale) + len(interrupted) + len(drafts)


def _needs_no_model(capture: Capture) -> bool:
    """A lookup answered from the database — the same test process_one uses."""
    return (
        capture.mode in (CaptureMode.CAPTURE, CaptureMode.ASK)
        and not capture.context_items
        and (
            tasklist.parse_request(capture.raw_text) is not None
            or focus.is_request(capture.raw_text)
            or plan_request.parse(capture.raw_text) is not None
        )
    )


def _claim_next() -> Capture | None:
    with session() as s:
        pending = select(Capture).where(Capture.status == CaptureStatus.PENDING).order_by(Capture.id)
        capture = s.scalars(pending.limit(1)).first()
        if capture is None:
            return None
        if capture.error_message:
            # The oldest one waits for its model server. A lookup behind it
            # needs none and changes nothing, so it may go first; anything
            # else keeps its place — it may refer to what the waiting one
            # creates (review of E79).
            lookup = next((later for later in s.scalars(pending.offset(1)) if _needs_no_model(later)), None)
            capture = lookup or capture
        capture.status = CaptureStatus.PROCESSING
        capture.attempts += 1
        return capture


def process_one(client: LlmClient) -> bool:
    """Process the next pending capture, else the next plan draft. True if one was processed."""
    started = datetime.now()
    capture = _claim_next()
    if capture is None:
        # Plan drafts wait behind the chat: a person typing is waiting for that.
        return plan_draft.process_one(client)
    try:
        # Tokens of the visible answer go into the live buffer for this capture;
        # the chat views read it while the status is still PROCESSING.
        if not (capture.raw_text or "").strip():
            # A recording whose transcription died (see reset_stale) has nothing
            # to summarize; a model asked to condense silence invents a meeting.
            raise ValueError("the recording has no transcript")
        pipeline = Pipeline(
            client,
            on_token=stream.collector(capture.id),
            on_found=lambda found, capture_id=capture.id: stream.publish_found(capture_id, found),
        )
        # "What is still open" is a lookup, not a generation: the list of open
        # tasks is answered from the database, exactly and without a model —
        # and it is the same answer whether the app is on a model or not. The
        # modes that exist to *produce* something (a report, a meeting page, a
        # web answer) are left to their own pipeline.
        # Entries attached to the message: the message is about them, so the
        # generic "what is open" lookup does not answer it.
        context = capture_service.context_entries(capture)
        request = (
            tasklist.parse_request(capture.raw_text)
            if capture.mode in (CaptureMode.CAPTURE, CaptureMode.ASK) and not context
            else None
        )
        # "Einkaufsliste für das Bolognese-Rezept": the ingredients stand in
        # the recipe's notes; the app reads them itself (GUPPI entry 1435).
        recipe = (
            shopping_from.find_recipe(capture.raw_text, context)
            if capture.mode in (CaptureMode.CAPTURE, CaptureMode.ASK)
            else None
        )
        # "Plane mein Wochenende": the plan and its draft in one step (#1639).
        planning = (
            plan_request.parse(capture.raw_text)
            if capture.mode in (CaptureMode.CAPTURE, CaptureMode.ASK) and not context
            else None
        )
        if recipe is not None:
            summary = shopping_from.summary(recipe)
        elif planning is not None:
            summary = plan_request.summary(planning)
        elif request is not None:
            summary = tasklist.summary(request)
        elif capture.mode in (CaptureMode.CAPTURE, CaptureMode.ASK) and not context and focus.is_request(
            capture.raw_text
        ):
            # "What am I busy with?" is a lookup too: counted from the tags.
            summary = focus.summary()
        elif capture.mode == CaptureMode.ASK:
            summary = pipeline.process_ask(capture.raw_text, context=context)
        elif capture.mode == CaptureMode.REVIEW:
            summary = pipeline.process_review(capture.raw_text)
        elif capture.mode == CaptureMode.RESEARCH:
            summary = pipeline.process_research(capture.raw_text, context=context)
        elif capture.mode == CaptureMode.MEETING:
            # The page goes straight into the wiki. There is no draft editor to
            # confirm it any more; the first chat view jumps to the saved entry
            # and offers undo once, which is the safety net that remains.
            summary = pipeline.process_meeting(capture.raw_text)
            # Where the page belongs, decided here while the capture (and with
            # it the recording time) is in hand: the calendar names the meeting
            # when an appointment covers it.
            meeting_service.apply_filing(summary, capture)
        else:
            summary = pipeline.process(capture.raw_text, capture_id=capture.id, context=context)
        message_id = None
        with session() as s:
            message = ChatMessage(capture_id=capture.id, summary_json=summary)
            s.add(message)
            s.flush()  # the accept below needs the id
            message_id = message.id
            row = s.get(Capture, capture.id)
            row.status = CaptureStatus.DONE
            row.error_message = None  # a wait that is over
            row.processed_at = datetime.now()
        _waiting_since.pop(capture.id, None)
        if capture.mode == CaptureMode.MEETING and message_id is not None:
            meeting_service.accept(message_id, automatic=True)
    except (SchemaValidationFailed, Exception) as e:  # noqa: BLE001 — any failure must surface, not block
        if (
            _unreachable(e)
            and datetime.now() - _waiting_since.setdefault(capture.id, started) < ENGINE_WAIT_LIMIT
            and not _wrote(started)
        ):
            # Since colibri sleeps when idle (#1733), the first capture after a pause always waits: no warning.
            log.info("capture %s waits for its model server: %s: %s", capture.id, type(e).__name__, e)
            with session() as s:
                row = s.get(Capture, capture.id)
                row.status = CaptureStatus.PENDING
                # Shown in the chat bubble while it waits (chat.waiting).
                row.error_message = f"{type(e).__name__}: {e}"
            raise EngineWaiting(str(e)) from e
        _waiting_since.pop(capture.id, None)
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
    on_waiting: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Worker loop, runs for the lifetime of the app.

    Processes only while holding the outbox lock; otherwise it retries
    acquiring it and reports the state change through on_active, so the UI can
    say why nothing is being processed. While the model server is not there it
    waits longer and longer (engine_wait_seconds) and says so once per outage
    through on_waiting.
    """
    lock = lock if lock is not None else WorkerLock()
    active: bool | None = None
    waits = 0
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
            except EngineWaiting:
                waits += 1
                if waits == 1 and on_waiting is not None:
                    await on_waiting()
                await asyncio.sleep(engine_wait_seconds(waits))
                continue
            except Exception:  # pragma: no cover — loop must survive anything
                log.exception("worker iteration crashed")
                processed = False
            # Done, or nothing left to do: the next outage is a new one and is
            # announced again.
            waits = 0
            if processed and on_processed is not None:
                await on_processed()
            if not processed:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
    finally:
        lock.release()
