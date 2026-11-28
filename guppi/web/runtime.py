"""Background life of the app: outbox worker, reminders, syncs.

One worker for the capture queue, one minute loop for reminders,
calendar/mail sync, backups and the day-old media sweep. The worker lock decides
which process actually works the queue when the app is started twice.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import date, datetime

from guppi import worker
from guppi.i18n import t
from guppi.llm.client import LlmClient
from guppi.services import atlassian_sync, housekeeping, ics_sync,mail_sync, recurrence, reminders, research, transfer

log = logging.getLogger(__name__)


def other_instance_notice() -> str:
    """The notice when another instance holds the work queue, in the UI language."""
    return t("worker.idle")


class EventBus:
    """Tiny in-memory notice stream for the browser (polled, not SSE)."""

    def __init__(self, limit: int = 100) -> None:
        self.events: deque[dict] = deque(maxlen=limit)
        self._next = 1

    def push(self, message: str, kind: str = "info") -> None:
        if not message:
            return
        self.events.append(
            {"id": self._next, "message": message, "kind": kind, "at": datetime.now().isoformat(timespec="seconds")}
        )
        self._next += 1

    def since(self, event_id: int) -> list[dict]:
        return [event for event in self.events if event["id"] > event_id]


class Runtime:
    def __init__(self, client: LlmClient):
        self.client = client
        self.events = EventBus()
        self._tasks: list[asyncio.Task] = []
        self._last_research_message: int | None = None

    def start(self) -> None:
        if self._tasks:
            return
        self._tasks = [
            asyncio.create_task(self._run_worker()),
            asyncio.create_task(self._reminder_loop()),
        ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks = []

    # --- worker -----------------------------------------------------------

    async def _run_worker(self) -> None:
        await worker.run(
            self.client,
            self._on_capture_processed,
            on_active=self._on_worker_active,
            on_waiting=self._on_engine_waiting,
        )

    async def _on_capture_processed(self) -> None:
        self.events.push("capture done", "ok")
        await self._announce_research()
        asyncio.create_task(self._push_mail())

    async def _announce_research(self) -> None:
        """A research that ran on its own says so — even from another page.

        The answer is in the notes of the entry it belongs to. The user has to
        be told about it, or they never learn that the app went to the web.
        """
        try:
            found = await asyncio.to_thread(research.latest_summary)
        except Exception:  # noqa: BLE001 — a notice must never crash the app
            log.warning("reading the research summary failed", exc_info=True)
            return
        if not found or found["message_id"] == self._last_research_message:
            return
        self._last_research_message = found["message_id"]
        self.events.push(t("chat.research.note", title=found["title"]), "ok")

    async def _push_mail(self) -> None:
        try:
            sent = await asyncio.to_thread(mail_sync.push_pending)
        except Exception as error:  # noqa: BLE001 — an unreachable mailbox is not a crash
            log.warning("mail push failed", exc_info=True)
            self.events.push(str(error) or type(error).__name__, "error")
            return
        if sent:
            self.events.push(mail_sync.sent_notice(sent), "ok")

    async def _on_engine_waiting(self) -> None:
        self.events.push(t("worker.engine_waiting"), "info")

    async def _on_worker_active(self, active: bool) -> None:
        if not active:
            self.events.push(other_instance_notice(), "info")

    # --- reminders and the daily housekeeping -----------------------------

    async def _reminder_loop(self) -> None:
        last_roll = None
        while True:
            try:
                fired = await reminders.fire_due()
                if last_roll != date.today():
                    recurrence.roll()
                    last_roll = date.today()
                if fired:
                    self.events.push(reminders.fired_notice(fired), "ok")
                await self._maybe_sync_calendar()
                await self._maybe_sync_atlassian()
                await self._maybe_sync_mail()
                self._maybe_auto_export()
                await self._maybe_sweep()
            except Exception:  # noqa: BLE001 — the loop must survive anything
                log.exception("reminder loop iteration failed")
            await asyncio.sleep(60)

    async def _maybe_sync_calendar(self) -> None:
        if not ics_sync.is_due():
            return
        report = await asyncio.to_thread(ics_sync.sync_configured)
        if report.error:
            self.events.push(t("sync.calendar.failed", error=report.error), "error")
        elif report.changed:
            self.events.push(t("sync.calendar.updated"), "ok")

    async def _maybe_sync_atlassian(self) -> None:
        if not atlassian_sync.is_due():
            return
        report = await asyncio.to_thread(atlassian_sync.sync_configured)
        if report.error:
            self.events.push(t("sync.atlassian.failed", error=report.error), "error")
        elif report.changed:
            self.events.push(t("sync.atlassian.updated"), "ok")

    async def _maybe_sync_mail(self) -> None:
        if not mail_sync.is_due():
            return
        report = await asyncio.to_thread(mail_sync.run)
        if report.error:
            self.events.push(t("sync.mail.failed", error=report.error), "error")
        elif report.sent or report.received:
            self.events.push(t("sync.mail.synced"), "ok")

    def _maybe_auto_export(self) -> None:
        if transfer.auto_is_due() and transfer.auto_export() is not None:
            self.events.push(t("backup.written"), "ok")

    async def _maybe_sweep(self) -> None:
        if not housekeeping.is_due():
            return
        removed = await asyncio.to_thread(housekeeping.sweep)
        if removed:
            self.events.push(housekeeping.removed_notice(removed), "info")
