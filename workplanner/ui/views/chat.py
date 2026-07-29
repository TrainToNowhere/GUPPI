"""Chat screen: capture input, mode selection, history, undo, retry.

UI details per lesson learned #10: auto-scroll on incoming answers,
timestamps bottom-right in every bubble, and the mode dropdown jumps back to
"capture" after every send.

While an answer is being generated its tokens are shown as they arrive, from
the live buffer in services/stream.py.
"""

from __future__ import annotations

import asyncio
import logging

import flet as ft

from workplanner.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from workplanner.i18n import t
from workplanner.services import capture as capture_service
from workplanner.services import stream
from workplanner.services.voice import VoiceCapture, VoiceUnavailable

# Repaint cadence for a streaming answer. Fast enough to read as typing, slow
# enough that a repaint per token never happens.
STREAM_POLL_SECONDS = 0.2


class ChatView:
    def __init__(self, page: ft.Page):
        self.page = page
        # A local recorder for the mic button — independent of the global
        # push-to-talk hotkey, which many desktops (Wayland) block.
        self.voice = VoiceCapture(
            on_captured=self._on_voice_captured, on_error=self._on_voice_error
        )
        self._voice_message: str | None = None
        # The bubble currently receiving live tokens, if any.
        self._stream_capture_id: int | None = None
        self._stream_text: ft.Text | None = None
        self._stream_task_started = False
        self._refreshed_for: int | None = None  # capture the loop already rebuilt for
        self.messages = ft.ListView(
            expand=True, spacing=10, padding=14, auto_scroll=True
        )
        self.mode_dd = ft.Dropdown(
            label=t("chat.mode"),
            value=CaptureMode.CAPTURE.value,
            width=170,
            options=[
                ft.dropdown.Option(mode.value, t(f"chat.mode.{mode.value}"))
                for mode in CaptureMode
            ],
        )
        self.input_tf = ft.TextField(
            hint_text=t("chat.input.hint"),
            expand=True,
            multiline=True,
            min_lines=1,
            max_lines=4,
            shift_enter=True,
            on_submit=self._send,
        )
        self.mic_btn = ft.IconButton(
            ft.Icons.MIC_NONE, tooltip=t("chat.voice"), on_click=self._toggle_voice
        )
        send_btn = ft.IconButton(
            ft.Icons.SEND, tooltip=t("chat.send"), on_click=self._send
        )
        self.control = ft.Column(
            [
                ft.Container(
                    ft.Row([self.mode_dd], alignment=ft.MainAxisAlignment.END),
                    padding=ft.padding.only(10, 10, 10, 0),
                ),
                self.messages,
                ft.Container(
                    ft.Row([self.input_tf, self.mic_btn, send_btn]), padding=10
                ),
            ],
            expand=True,
        )

    def refresh(self) -> None:
        rows: list[ft.Control] = []
        self._stream_capture_id = None  # re-established by the bubbles below
        self._stream_text = None
        for capture, message in capture_service.history():
            rows.append(self._user_bubble(capture))
            rows.append(self._response_bubble(capture, message))
        self.messages.controls = rows
        if self.messages.page is not None:
            self.messages.update()
        if not self._stream_task_started:
            self._stream_task_started = True
            self.page.run_task(self._stream_loop)

    # --- bubbles ---------------------------------------------------------

    def _timestamp(self, value) -> ft.Control:
        return ft.Text(value.strftime("%d.%m. %H:%M"), size=10, color=ft.Colors.OUTLINE)

    def _bubble(
        self, content: list[ft.Control], timestamp, right: bool, bgcolor: str
    ) -> ft.Control:
        body = ft.Column(
            content
            + [
                ft.Row([self._timestamp(timestamp)], alignment=ft.MainAxisAlignment.END)
            ],
            tight=True,
            spacing=4,
        )
        return ft.Row(
            [
                ft.Container(
                    body,
                    bgcolor=bgcolor,
                    border_radius=12,
                    padding=10,
                    width=520,
                )
            ],
            alignment=ft.MainAxisAlignment.END if right else ft.MainAxisAlignment.START,
        )

    def _user_bubble(self, capture: Capture) -> ft.Control:
        return self._bubble(
            [ft.Text(capture.raw_text)],
            capture.created_at,
            right=True,
            bgcolor=ft.Colors.PRIMARY_CONTAINER,
        )

    def _response_bubble(
        self, capture: Capture, message: ChatMessage | None
    ) -> ft.Control:
        timestamp = capture.processed_at or capture.created_at
        if capture.status in (CaptureStatus.PENDING, CaptureStatus.PROCESSING):
            content: list[ft.Control] = [
                ft.Row(
                    [
                        ft.ProgressRing(width=14, height=14, stroke_width=2),
                        ft.Text(t("chat.processing")),
                    ]
                )
            ]
            if capture.status == CaptureStatus.PROCESSING:
                # Live tokens render as plain text: growing Markdown flickers,
                # because every unclosed ** or list item is re-laid-out as the
                # next chunk completes it. The finished answer below is Markdown.
                self._stream_capture_id = capture.id
                self._stream_text = ft.Text(stream.get(capture.id), selectable=True)
                content.insert(0, self._stream_text)
            return self._bubble(
                content,
                timestamp,
                right=False,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            )

        if capture.status == CaptureStatus.FAILED:
            content = [
                ft.Text(
                    t("chat.failed", error=capture.error_message or "?"),
                    color=ft.Colors.ERROR,
                ),
                ft.Row(
                    [
                        ft.TextButton(
                            t("chat.retry"),
                            icon=ft.Icons.REFRESH,
                            on_click=lambda e, cid=capture.id: self._retry(cid),
                        )
                    ]
                ),
            ]
            return self._bubble(
                content, timestamp, right=False, bgcolor=ft.Colors.ERROR_CONTAINER
            )

        # DONE
        summary = message.summary_json if message else {}
        content = self._summary_lines(summary)
        has_changes = bool(summary.get("created") or summary.get("applied"))
        if has_changes and not summary.get("undone") and message is not None:
            content.append(
                ft.Row(
                    [
                        ft.TextButton(
                            t("action.undo"),
                            icon=ft.Icons.UNDO,
                            on_click=lambda e, mid=message.id: self._undo(mid),
                        )
                    ]
                )
            )
        return self._bubble(
            content, timestamp, right=False, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST
        )

    def _summary_lines(self, summary: dict) -> list[ft.Control]:
        lines: list[ft.Control] = []
        created = summary.get("created", [])
        applied = summary.get("applied", [])
        unresolved = summary.get("unresolved", [])
        answer = summary.get("answer")
        if answer:
            # ASK answers are plain text, REVIEW/briefing may be Markdown.
            lines.append(ft.Markdown(answer, selectable=True))
        if created:
            lines.append(ft.Text(t("chat.created"), weight=ft.FontWeight.BOLD, size=13))
            for entry in created:
                lines.append(
                    ft.Text(
                        f"• {t('item.type.' + entry['type'])}: {entry['title']}",
                        size=13,
                    )
                )
        if applied:
            lines.append(ft.Text(t("chat.applied"), weight=ft.FontWeight.BOLD, size=13))
            for change in applied:
                lines.append(
                    ft.Text(f"• {change.get('reason') or change['action']}", size=13)
                )
        if unresolved:
            lines.append(
                ft.Text(
                    t("chat.unresolved", n=len(unresolved)),
                    color=ft.Colors.TERTIARY,
                    size=13,
                )
            )
            for reason in unresolved:
                lines.append(ft.Text(f"• {reason}", size=12, color=ft.Colors.TERTIARY))
        if not answer and not created and not applied and not unresolved:
            # honest no-op (lesson learned #5); undo button is hidden then
            lines.append(ft.Text(t("chat.noop"), italic=True))
        if summary.get("undone"):
            lines.append(ft.Text(t("chat.undone"), italic=True, size=12))
        return lines

    # --- live answer -------------------------------------------------------

    async def _stream_loop(self) -> None:
        """Repaint the streaming bubble from the live buffer, for the lifetime
        of the view.

        Polling rather than a callback per token: the tokens arrive in the
        worker thread, and one repaint per tick keeps the event loop free no
        matter how fast the model writes. It also has to run continuously — a
        capture goes from PENDING to PROCESSING with no event in between, so a
        starting answer is something the view notices, not something it is told.
        """
        while True:
            try:
                self._stream_tick()
            except Exception:  # noqa: BLE001 — a lifetime loop must survive
                logging.getLogger(__name__).exception("stream tick failed")
            await asyncio.sleep(STREAM_POLL_SECONDS)

    def _stream_tick(self) -> None:
        live = stream.active()
        if live is None:
            return
        capture_id, text = live
        if capture_id != self._stream_capture_id and capture_id != self._refreshed_for:
            # First tokens of a new answer: rebuild once, so the bubble for this
            # capture exists and can be filled from here on.
            self._refreshed_for = capture_id
            self.refresh()
        # An empty buffer keeps the last text: the capture is finishing, and the
        # refresh that swaps in the stored answer is already on its way.
        if (
            capture_id != self._stream_capture_id
            or not text
            or self._stream_text is None
            or text == self._stream_text.value
        ):
            return
        self._stream_text.value = text
        if self._stream_text.page is not None:
            self._stream_text.update()
            self.messages.scroll_to(offset=-1)

    # --- actions -----------------------------------------------------------

    def _send(self, e: ft.ControlEvent) -> None:
        text = (self.input_tf.value or "").strip()
        if not text:
            return
        capture_service.enqueue(text, CaptureMode(self.mode_dd.value))
        self.input_tf.value = ""
        self.mode_dd.value = CaptureMode.CAPTURE.value  # lesson learned #10
        self.refresh()
        self.input_tf.focus()
        self.page.update()

    # --- voice (mic button) -----------------------------------------------

    def _toggle_voice(self, e: ft.ControlEvent) -> None:
        if self.voice.recording:
            self.voice.finish_recording()  # transcription + enqueue run in the background
            self._set_mic(recording=False)
            self.page.open(ft.SnackBar(ft.Text(t("voice.transcribing"))))
            return
        try:
            self.voice.begin_recording()
        except VoiceUnavailable as error:
            self.page.open(ft.SnackBar(ft.Text(t("voice.unavailable", error=error))))
            return
        self._set_mic(recording=True)

    def _set_mic(self, recording: bool) -> None:
        self.mic_btn.icon = (
            ft.Icons.STOP_CIRCLE_OUTLINED if recording else ft.Icons.MIC_NONE
        )
        self.mic_btn.icon_color = ft.Colors.ERROR if recording else None
        self.mic_btn.tooltip = t("chat.voice.stop") if recording else t("chat.voice")
        if self.mic_btn.page is not None:
            self.mic_btn.update()

    def _on_voice_captured(self) -> None:
        """Called from the transcription thread once a dictation is enqueued."""
        self.page.run_task(self._refresh_async)

    def _on_voice_error(self, message: str) -> None:
        """Called from the transcription thread when nothing usable came back."""
        self._voice_message = message
        self.page.run_task(self._show_voice_message)

    async def _refresh_async(self) -> None:
        self.refresh()

    async def _show_voice_message(self) -> None:
        if self._voice_message is not None:
            self.page.open(ft.SnackBar(ft.Text(self._voice_message)))
            self._voice_message = None

    def _retry(self, capture_id: int) -> None:
        capture_service.retry(capture_id)
        self.refresh()

    def _undo(self, message_id: int) -> None:
        capture_service.undo(message_id)
        self.refresh()
        self.page.open(ft.SnackBar(t.Text(t("chat.undone"))))
