"""Chat: capture input, mode selection, history, undo, retry.

Same rules as the Flet chat (ui/views/chat.py): auto-scroll to the newest
message, and the mode falls back to CAPTURE after every send. Sending only
enqueues — the outbox worker in tui/app.py picks it up and calls back here.
"""

from __future__ import annotations

from datetime import datetime

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Markdown, Select, Static

from workplanner.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from workplanner.i18n import t
from workplanner.paths import log_path
from workplanner.services import capture as capture_service
from workplanner.services.voice import VoiceCapture, VoiceUnavailable


class ChatView(Vertical):
    BINDINGS = [
        ("ctrl+m", "cycle_mode", t("chat.mode")),
        # Two keys for one action: terminals and IDEs swallow function keys
        # often enough (JetBrains binds F2) that voice input must not depend on
        # F2 alone. The mic button next to the mode select does the same thing.
        ("f2", "toggle_voice", t("chat.voice")),
        ("ctrl+r", "toggle_voice", t("chat.voice")),
    ]

    def __init__(self) -> None:
        super().__init__(id="chat")
        # A local recorder, independent of the global push-to-talk hotkey, which
        # many desktops (Wayland) block.
        self.voice = VoiceCapture(on_captured=self._on_voice_captured, on_error=self._on_voice_error)

    def compose(self) -> ComposeResult:
        with Horizontal(id="chat-header"):
            yield Select(
                [(t(f"chat.mode.{mode.value}"), mode.value) for mode in CaptureMode],
                value=CaptureMode.CAPTURE.value,
                allow_blank=False,
                id="mode",
            )
            yield Button(f"● {t('chat.voice')}", id="mic", compact=True)
        yield VerticalScroll(id="messages")
        yield Static("", id="voice-status", classes="hint hidden")
        yield Input(placeholder=t("chat.input.hint"), id="chat-input")

    async def on_mount(self) -> None:
        await self.refresh_view()

    def focus_input(self) -> None:
        """Called by the shell when the view becomes active — the view mounts
        hidden at startup and must not steal focus from the navigation then."""
        self.query_one("#chat-input", Input).focus()

    # --- rendering ---------------------------------------------------------

    async def refresh_view(self) -> None:
        container = self.query_one("#messages", VerticalScroll)
        await container.remove_children()
        for capture, message in capture_service.history():
            await container.mount(*self._user_bubble(capture))
            await container.mount(*self._response_bubble(capture, message))
        container.scroll_end(animate=False)

    def _stamp(self, value: datetime) -> str:
        return f"[dim]{value.strftime('%d.%m. %H:%M')}[/dim]"

    def _user_bubble(self, capture: Capture):
        return [Static(f"{capture.raw_text}\n{self._stamp(capture.created_at)}", classes="bubble user")]

    def _response_bubble(self, capture: Capture, message: ChatMessage | None):
        stamp = self._stamp(capture.processed_at or capture.created_at)

        if capture.status in (CaptureStatus.PENDING, CaptureStatus.PROCESSING):
            return [Static(f"[dim]{t('chat.processing')}[/dim]\n{stamp}", classes="bubble assistant pending")]

        if capture.status == CaptureStatus.FAILED:
            return [
                Static(
                    f"[red]{t('chat.failed', error=capture.error_message or '?')}[/red]\n{stamp}",
                    classes="bubble assistant failed",
                ),
                Horizontal(
                    Button(t("chat.retry"), id=f"retry-{capture.id}", compact=True), classes="bubble-actions"
                ),
            ]

        summary = message.summary_json if message else {}
        widgets = self._summary_widgets(summary, stamp)
        has_changes = bool(summary.get("created") or summary.get("applied"))
        if has_changes and not summary.get("undone") and message is not None:
            widgets.append(
                Horizontal(
                    Button(t("action.undo"), id=f"undo-{message.id}", compact=True), classes="bubble-actions"
                )
            )
        return widgets

    def _summary_widgets(self, summary: dict, stamp: str) -> list:
        created = summary.get("created", [])
        applied = summary.get("applied", [])
        unresolved = summary.get("unresolved", [])
        answer = summary.get("answer")

        widgets: list = []
        # ASK answers are plain text, REVIEW/RESEARCH may be Markdown — render
        # both as Markdown, which degrades to plain text on its own.
        if answer:
            widgets.append(Markdown(answer, classes="bubble assistant"))

        lines: list[str] = []
        if created:
            lines.append(f"[b]{t('chat.created')}[/b]")
            lines += [f"• {t('item.type.' + e['type'])}: {e['title']}" for e in created]
        if applied:
            lines.append(f"[b]{t('chat.applied')}[/b]")
            lines += [f"• {c.get('reason') or c['action']}" for c in applied]
        if unresolved:
            lines.append(f"[yellow]{t('chat.unresolved', n=len(unresolved))}[/yellow]")
            lines += [f"[yellow]• {reason}[/yellow]" for reason in unresolved]
        if not answer and not created and not applied and not unresolved:
            lines.append(f"[dim]{t('chat.noop')}[/dim]")  # honest no-op, no undo button
        if summary.get("undone"):
            lines.append(f"[dim]{t('chat.undone')}[/dim]")

        lines.append(stamp)
        widgets.append(Static("\n".join(lines), classes="bubble assistant"))
        return widgets

    # --- actions -----------------------------------------------------------

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return
        mode = CaptureMode(self.query_one("#mode", Select).value)
        capture_service.enqueue(text, mode)
        event.input.value = ""
        self.query_one("#mode", Select).value = CaptureMode.CAPTURE.value
        await self.refresh_view()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "mic":
            self.action_toggle_voice()
            self.query_one("#chat-input", Input).focus()  # typing stays possible while recording
            return
        if button_id.startswith("retry-"):
            capture_service.retry(int(button_id.removeprefix("retry-")))
        elif button_id.startswith("undo-"):
            capture_service.undo(int(button_id.removeprefix("undo-")))
            self.notify(t("chat.undone"))
        else:
            return
        await self.refresh_view()

    def action_cycle_mode(self) -> None:
        select = self.query_one("#mode", Select)
        modes = [mode.value for mode in CaptureMode]
        select.value = modes[(modes.index(select.value) + 1) % len(modes)]

    # --- voice -------------------------------------------------------------

    def action_toggle_voice(self) -> None:
        if self.voice.recording:
            self.voice.finish_recording()  # transcription + enqueue run in the background
            self._set_voice_state("transcribing")
            return
        try:
            self.voice.begin_recording()
        except VoiceUnavailable as error:
            # Missing extras or a busy device — say which, instead of a dead key.
            self.notify(t("voice.unavailable", error=error), severity="warning", timeout=10)
            self._set_voice_state("idle")
            return
        self._set_voice_state("recording")

    def _set_voice_state(self, state: str) -> None:
        """One place for the three visible states, so the button and the status
        line can never disagree about whether the mic is open."""
        status = self.query_one("#voice-status", Static)
        button = self.query_one("#mic", Button)
        if state == "recording":
            status.update(f"[red]● {t('voice.recording')}[/red]")
            status.remove_class("hidden")
            button.label = f"■ {t('chat.voice.stop')}"
            button.variant = "error"
        elif state == "transcribing":
            status.update(f"[dim]{t('voice.transcribing')}[/dim]")
            status.remove_class("hidden")
            button.label = f"● {t('chat.voice')}"
            button.variant = "default"
        else:
            status.add_class("hidden")
            button.label = f"● {t('chat.voice')}"
            button.variant = "default"

    def _on_voice_captured(self) -> None:
        """Called from the transcription thread once a dictation is enqueued."""
        self.app.call_from_thread(self._voice_done)

    def _on_voice_error(self, message: str) -> None:
        """Called from the transcription thread when nothing usable came back."""
        self.app.call_from_thread(self._voice_failed, message)

    def _voice_done(self) -> None:
        self._set_voice_state("idle")
        self.run_worker(self.refresh_view())

    def _voice_failed(self, message: str) -> None:
        self._set_voice_state("idle")
        # The full traceback is in the log file — a toast cannot carry one.
        self.notify(f"{message}\n{t('log.see', path=log_path())}", severity="warning", timeout=15)
