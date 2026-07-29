"""Chat: capture input, mode selection, history, undo, retry.

Same rules as the Flet chat (ui/views/chat.py): auto-scroll to the newest
message, the mode falls back to CAPTURE after every send, and a running answer
is shown token by token from the live buffer. Sending only enqueues — the
outbox worker in tui/app.py picks it up and calls back here.
"""

from __future__ import annotations

from datetime import datetime

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.widgets import Button, Input, Markdown, Select, Static

from workplanner.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from workplanner.i18n import t
from workplanner.paths import log_path
from workplanner.services import capture as capture_service
from workplanner.services import stream
from workplanner.services.voice import VoiceCapture, VoiceUnavailable

# Repaint cadence for a streaming answer — see ui/views/chat.py.
STREAM_POLL_SECONDS = 0.2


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
        # The bubble currently receiving live tokens, if any.
        self._stream_capture_id: int | None = None
        self._stream_shown = ""
        self._stream_stamp = ""
        self._refreshed_for: int | None = None  # capture the tick already rebuilt for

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
        # Poll the live buffer instead of letting the worker thread push: one
        # repaint per tick, however fast the model writes.
        self.set_interval(STREAM_POLL_SECONDS, self._tick_stream)

    def focus_input(self) -> None:
        """Called by the shell when the view becomes active — the view mounts
        hidden at startup and must not steal focus from the navigation then."""
        self.query_one("#chat-input", Input).focus()

    # --- rendering ---------------------------------------------------------

    async def refresh_view(self) -> None:
        container = self.query_one("#messages", VerticalScroll)
        await container.remove_children()
        self._stream_capture_id = None  # re-established by the bubbles below
        self._stream_shown = ""
        for capture, message in capture_service.history():
            await container.mount(*self._user_bubble(capture))
            await container.mount(*self._response_bubble(capture, message))
        container.scroll_end(animate=False)

    def _stamp(self, value: datetime) -> str:
        return value.strftime("%d.%m. %H:%M")

    def _user_bubble(self, capture: Capture):
        body = Content.assemble(capture.raw_text, "\n", (self._stamp(capture.created_at), "dim"))
        return [Static(body, classes="bubble user")]

    def _response_bubble(self, capture: Capture, message: ChatMessage | None):
        stamp = self._stamp(capture.processed_at or capture.created_at)

        if capture.status in (CaptureStatus.PENDING, CaptureStatus.PROCESSING):
            if capture.status != CaptureStatus.PROCESSING:
                return [Static(self._stream_body("", stamp), classes="bubble assistant pending")]
            # Live tokens render as plain text, not Markdown: growing Markdown
            # re-parses on every chunk and flickers. The finished answer, one
            # refresh later, is Markdown again.
            self._stream_capture_id = capture.id
            self._stream_shown = stream.get(capture.id)
            self._stream_stamp = stamp
            return [
                Static(
                    self._stream_body(self._stream_shown, stamp),
                    id=f"stream-{capture.id}",
                    classes="bubble assistant pending",
                )
            ]

        if capture.status == CaptureStatus.FAILED:
            return [
                Static(
                    Content.assemble(
                        (t("chat.failed", error=capture.error_message or "?"), "red"), "\n", (stamp, "dim")
                    ),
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

        # Assembled, not formatted into markup: titles and reasons come from the
        # model, and a single "[" in one of them would break the whole bubble.
        lines: list[Content] = []
        if created:
            lines.append(Content.styled(t("chat.created"), "bold"))
            lines += [Content(f"• {t('item.type.' + e['type'])}: {e['title']}") for e in created]
        if applied:
            lines.append(Content.styled(t("chat.applied"), "bold"))
            lines += [Content(f"• {c.get('reason') or c['action']}") for c in applied]
        if unresolved:
            lines.append(Content.styled(t("chat.unresolved", n=len(unresolved)), "yellow"))
            lines += [Content.styled(f"• {reason}", "yellow") for reason in unresolved]
        if not answer and not created and not applied and not unresolved:
            lines.append(Content.styled(t("chat.noop"), "dim"))  # honest no-op, no undo button
        if summary.get("undone"):
            lines.append(Content.styled(t("chat.undone"), "dim"))

        lines.append(Content.styled(stamp, "dim"))
        widgets.append(Static(Content("\n").join(lines), classes="bubble assistant"))
        return widgets

    # --- live answer -------------------------------------------------------

    def _stream_body(self, text: str, stamp: str) -> Content:
        """Model output as content, never as markup.

        Escaping it into a markup string is not enough: escape() only escapes
        complete "[…]" tags, and a stream cuts text at arbitrary points, so a
        dangling "[" from a half-arrived "[Link](…)" arrives regularly. The
        parser then reads the timestamp that follows as that tag's body and
        raises on the closing tag. Assembling the styles directly cannot break
        on any input.
        """
        if not text:
            return Content.assemble((t("chat.processing"), "dim"), "\n", (stamp, "dim"))
        return Content.assemble(text, "\n", (stamp, "dim"))

    def _tick_stream(self) -> None:
        """Show whatever answer is currently being written.

        Runs continuously rather than per answer: a capture goes from PENDING to
        PROCESSING with no event in between, so a starting answer is something
        the view notices, not something it is told.
        """
        live = stream.active()
        if live is None:
            return
        capture_id, text = live
        if capture_id != self._stream_capture_id and capture_id != self._refreshed_for:
            # First tokens of a new answer: rebuild once, so the bubble for this
            # capture exists and can be filled from here on.
            self._refreshed_for = capture_id
            self.run_worker(self.refresh_view())
            return
        # An empty buffer keeps the last text: the capture is finishing, and the
        # refresh that swaps in the stored answer is already on its way.
        if capture_id != self._stream_capture_id or not text or text == self._stream_shown:
            return
        bubble = next(iter(self.query(f"#stream-{capture_id}")), None)
        if bubble is None:  # a refresh removed it between tick and query
            return
        self._stream_shown = text
        bubble.update(self._stream_body(text, self._stream_stamp))
        self.query_one("#messages", VerticalScroll).scroll_end(animate=False)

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
