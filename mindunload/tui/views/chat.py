"""Chat: capture input, mode selection, history, undo, retry.

Same rules as the Flet chat (ui/views/chat.py): auto-scroll to the newest
message, the chosen mode is kept after a send (resetting it turned follow-up
questions into captures, which then created entries), every mode keeps its own
transcript — four different conversations sharing one input line — and a
running answer is shown token by token from the live buffer. Sending only
enqueues — the outbox worker in tui/app.py picks it up and calls back here.

Meetings are recorded here as well (`ctrl+t`, or the button in the header).
The recording is kept as a file and the bubble names it with its length — a
terminal cannot play it back, so it says where it lies instead. What comes
back is a wiki draft in an editable box with the button that files it; the
GUI's bubble does the same thing with a text field.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.widgets import (
    Button,
    Collapsible,
    Input,
    Label,
    Markdown,
    Select,
    Static,
    TextArea,
)

from mindunload.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from mindunload.i18n import t
from mindunload.paths import log_path
from mindunload.services import capture as capture_service
from mindunload.services import meeting as meeting_service
from mindunload.services import stream
from mindunload.services.voice import VoiceCapture, VoiceUnavailable

# Repaint cadence for a streaming answer — see ui/views/chat.py.
STREAM_POLL_SECONDS = 0.2

# How often the running-time of a meeting recording is redrawn.
CLOCK_TICK_SECONDS = 1.0

# Rows of the draft box. A condensed meeting is a page, not a line.
DRAFT_HEIGHT = 16


def format_clock(seconds: float) -> str:
    """Seconds as mm:ss (h:mm:ss past the hour) — a recording's length."""
    total = int(seconds)
    if total >= 3600:
        return f"{total // 3600}:{total // 60 % 60:02d}:{total % 60:02d}"
    return f"{total // 60}:{total % 60:02d}"


class ChatView(Vertical):
    BINDINGS = [
        ("ctrl+m", "cycle_mode", t("chat.mode")),
        # Two keys for one action: terminals and IDEs swallow function keys
        # often enough (JetBrains binds F2) that voice input must not depend on
        # F2 alone. The mic button next to the mode select does the same thing.
        ("f2", "toggle_voice", t("chat.voice")),
        ("ctrl+r", "toggle_voice", t("chat.voice")),
        ("ctrl+t", "toggle_meeting", t("meeting.record")),
    ]

    def __init__(self) -> None:
        super().__init__(id="chat")
        # A local recorder, independent of the global push-to-talk hotkey, which
        # many desktops (Wayland) block.
        self.voice = VoiceCapture(on_captured=self._on_voice_captured, on_error=self._on_voice_error)
        # Same machinery, two differences: the audio is kept, and the capture is
        # a MEETING — summarized into a wiki draft instead of parsed for entries.
        self.meeting = VoiceCapture(
            on_captured=self._on_voice_captured,
            on_error=self._on_voice_error,
            mode=CaptureMode.MEETING,
            keep_audio=True,
        )
        self._clock = None  # the timer counting a running recording up
        # Draft edits per message: the transcript is rebuilt whenever the worker
        # finishes anything, and an edit in progress must survive that.
        self._drafts: dict[int, dict[str, str]] = {}
        self._rebuilding = asyncio.Lock()
        # What the mode select currently shows, so a rebuild only touches it
        # when a count actually changed.
        self._mode_options: list[tuple[str, str]] = []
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
            yield Button(f"◉ {t('meeting.record')}", id="meeting", compact=True)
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

    @property
    def mode(self) -> CaptureMode:
        return CaptureMode(self.query_one("#mode", Select).value)

    async def refresh_view(self) -> None:
        # Rebuilding means clearing the transcript and mounting it again. Two of
        # those interleaved — a mode switch while the worker reports a result —
        # mount the same bubble twice, and Textual refuses a duplicate id.
        async with self._rebuilding:
            await self._rebuild()

    def _render_mode_options(self) -> None:
        """Every mode carries what arrived in it while you were elsewhere.

        On the selector rather than beside it: the count belongs to the mode it
        counts. set_options drops the selection, so it is set back afterwards —
        without prompting the change event, which would rebuild the transcript
        from inside the rebuild.
        """
        select = self.query_one("#mode", Select)
        current = select.value
        counts = capture_service.unseen_counts()
        options = [
            (
                t(f"chat.mode.{mode.value}")
                + (f"  ({counts.get(mode, 0)})" if counts.get(mode) else ""),
                mode.value,
            )
            for mode in CaptureMode
        ]
        if options == self._mode_options:
            return  # nothing changed; leave the widget (and its focus) alone
        self._mode_options = options
        with select.prevent(Select.Changed):
            select.set_options(options)
            select.value = current

    async def _rebuild(self) -> None:
        # Looking at a transcript is reading it — the badge of the mode on
        # screen is cleared before the counts are drawn.
        if getattr(self.app, "_active_view", lambda: self)() is self:
            capture_service.mark_seen(self.mode)
        self._render_mode_options()
        container = self.query_one("#messages", VerticalScroll)
        await container.remove_children()
        self._stream_capture_id = None  # re-established by the bubbles below
        self._stream_shown = ""
        history = capture_service.history(mode=self.mode)
        for capture, message in history:
            await container.mount(*self._user_bubble(capture))
            await container.mount(*self._response_bubble(capture, message))
        if not history:
            # An empty transcript must read as "this mode is empty", not as a
            # chat that failed to load.
            await container.mount(
                Static(
                    Content.styled(
                        t("chat.empty", mode=t(f"chat.mode.{self.mode.value}")), "dim"
                    ),
                    classes="empty",
                )
            )
        container.scroll_end(animate=False)

    async def on_select_changed(self, event: Select.Changed) -> None:
        """Another mode is another conversation — show it."""
        if event.select.id == "mode":
            await self.refresh_view()

    def _stamp(self, value: datetime) -> str:
        return value.strftime("%d.%m. %H:%M")

    def _user_bubble(self, capture: Capture):
        if capture.audio_path:
            return self._recording_bubble(capture)
        body = Content.assemble(capture.raw_text, "\n", (self._stamp(capture.created_at), "dim"))
        return [Static(body, classes="bubble user")]

    def _recording_bubble(self, capture: Capture):
        """A recording, named with its length — and the verbatim transcript
        folded away, because it is the raw material of the summary, not
        something to read every time the chat is opened."""
        head = Content.assemble(
            f"🎙 {t('meeting.note')} · {format_clock(capture.audio_seconds or 0)}\n",
            (capture.audio_path, "dim"),
            "\n",
            (self._stamp(capture.created_at), "dim"),
        )
        transcript = Collapsible(
            Static(Content(capture.raw_text)),
            title=t("meeting.transcript"),
            collapsed=True,
        )
        return [Static(head, classes="bubble user"), transcript]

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
        if summary.get("meeting") and message is not None:
            return self._draft_widgets(message, summary, stamp)
        widgets = self._summary_widgets(summary, stamp)
        has_changes = bool(summary.get("created") or summary.get("applied"))
        if has_changes and not summary.get("undone") and message is not None:
            widgets.append(
                Horizontal(
                    Button(t("action.undo"), id=f"undo-{message.id}", compact=True), classes="bubble-actions"
                )
            )
        return widgets

    # --- meeting draft -----------------------------------------------------

    def _draft_widgets(self, message: ChatMessage, summary: dict, stamp: str) -> list:
        """The condensed meeting, editable, with the button that files it.

        Text areas rather than a Markdown block: what the model misheard is
        corrected here, and only what stands here when the button is pressed
        goes into the wiki.
        """
        draft = self._drafts.get(message.id) or dict(summary["meeting"])
        accepted = summary.get("accepted_item_id")

        title = Input(value=draft.get("title", ""), id=f"draft-title-{message.id}")
        title.border_title = t("meeting.draft.title")
        text = TextArea(draft.get("text", ""), id=f"draft-text-{message.id}", soft_wrap=True)
        text.styles.height = DRAFT_HEIGHT

        widgets: list = [Label(t("meeting.draft"), classes="section")]
        if accepted:
            widgets.append(
                Static(
                    Content.styled(t("meeting.accepted", title=draft.get("title", "")), "dim")
                )
            )
        widgets += [
            title,
            text,
            Horizontal(
                Button(
                    t("meeting.accept.again") if accepted else t("meeting.accept"),
                    id=f"accept-{message.id}",
                    variant="primary",
                    compact=True,
                ),
                classes="bubble-actions",
            ),
            Static(Content.styled(stamp, "dim"), classes="bubble assistant"),
        ]
        return widgets

    def _draft_of(self, message_id: int) -> dict[str, str]:
        """What stands in the two boxes of this message right now."""
        title = next(iter(self.query(f"#draft-title-{message_id}")), None)
        text = next(iter(self.query(f"#draft-text-{message_id}")), None)
        draft = dict(self._drafts.get(message_id) or {})
        if title is not None:
            draft["title"] = title.value
        if text is not None:
            draft["text"] = text.text
        return draft

    async def _accept_draft(self, message_id: int) -> None:
        draft = self._draft_of(message_id)
        item = meeting_service.accept(message_id, draft.get("title"), draft.get("text"))
        if item is None:
            self.notify(t("meeting.accept.empty"), severity="warning")
            return
        self._drafts.pop(message_id, None)  # the stored draft is the truth from here on
        await self.refresh_view()
        self.notify(t("meeting.accepted", title=item.title))

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        """Keep an edit that a rebuild would otherwise drop — the transcript is
        rebuilt whenever the worker finishes anything."""
        widget_id = event.text_area.id or ""
        if widget_id.startswith("draft-text-"):
            message_id = int(widget_id.removeprefix("draft-text-"))
            self._drafts[message_id] = self._draft_of(message_id)

    def on_input_changed(self, event: Input.Changed) -> None:
        widget_id = event.input.id or ""
        if widget_id.startswith("draft-title-"):
            message_id = int(widget_id.removeprefix("draft-title-"))
            self._drafts[message_id] = self._draft_of(message_id)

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
        # Only the composer sends; Enter in a draft's title box must not post
        # the title as a new capture.
        if event.input.id != "chat-input":
            return
        text = event.value.strip()
        if not text:
            return
        capture_service.enqueue(text, self.mode)
        event.input.value = ""
        await self.refresh_view()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "mic":
            self.action_toggle_voice()
            self.query_one("#chat-input", Input).focus()  # typing stays possible while recording
            return
        if button_id == "meeting":
            self.action_toggle_meeting()
            return
        if button_id.startswith("accept-"):
            await self._accept_draft(int(button_id.removeprefix("accept-")))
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
        # Dictation is typing by voice, so it lands where typing would: in the
        # mode on screen.
        self.voice.mode = self.mode
        try:
            self.voice.begin_recording()
        except VoiceUnavailable as error:
            # Missing extras or a busy device — say which, instead of a dead key.
            self.notify(t("voice.unavailable", error=error), severity="warning", timeout=10)
            self._set_voice_state("idle")
            return
        self._set_voice_state("recording")

    # --- meeting recording -------------------------------------------------

    def action_toggle_meeting(self) -> None:
        if self.meeting.recording:
            self.meeting.finish_recording()  # transcription + enqueue run in the background
            self._set_meeting_state("transcribing")
            return
        try:
            self.meeting.begin_recording()
        except VoiceUnavailable as error:
            self.notify(t("voice.unavailable", error=error), severity="warning", timeout=10)
            self._set_meeting_state("idle")
            return
        # A meeting belongs in the meeting transcript, and that is where its
        # draft will appear — so the chat goes there now (the Select's change
        # event rebuilds the transcript).
        self.query_one("#mode", Select).value = CaptureMode.MEETING.value
        self._set_meeting_state("recording")

    def _set_meeting_state(self, state: str) -> None:
        """The three visible states of a meeting recording, in one place — a
        running recording is counted up, so an open microphone is never a thing
        you have to remember."""
        status = self.query_one("#voice-status", Static)
        button = self.query_one("#meeting", Button)
        if self._clock is not None:
            self._clock.stop()
            self._clock = None
        if state == "recording":
            self._tick_clock()
            self._clock = self.set_interval(CLOCK_TICK_SECONDS, self._tick_clock)
            status.remove_class("hidden")
            button.label = f"■ {t('meeting.record.stop')}"
            button.variant = "error"
        elif state == "transcribing":
            status.update(f"[dim]{t('meeting.transcribing')}[/dim]")
            status.remove_class("hidden")
            button.label = f"◉ {t('meeting.record')}"
            button.variant = "default"
        else:
            status.add_class("hidden")
            button.label = f"◉ {t('meeting.record')}"
            button.variant = "default"

    def _tick_clock(self) -> None:
        self.query_one("#voice-status", Static).update(
            f"[red]● {t('meeting.recording', clock=format_clock(self.meeting.elapsed_seconds))}[/red]"
        )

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

    def _reset_recorders(self) -> None:
        """Both recorders share these callbacks, so a finished transcription
        clears whichever of the two is not running — but never the one that is:
        the next recording may already have been started."""
        if not self.meeting.recording:
            self._set_meeting_state("idle")
        if not self.voice.recording:
            self._set_voice_state("idle")

    def _on_voice_captured(self) -> None:
        """Called from the transcription thread once a dictation is enqueued."""
        self.app.call_from_thread(self._voice_done)

    def _on_voice_error(self, message: str) -> None:
        """Called from the transcription thread when nothing usable came back."""
        self.app.call_from_thread(self._voice_failed, message)

    def _voice_done(self) -> None:
        self._reset_recorders()
        self.run_worker(self.refresh_view())

    def _voice_failed(self, message: str) -> None:
        self._reset_recorders()
        # The full traceback is in the log file — a toast cannot carry one.
        self.notify(f"{message}\n{t('log.see', path=log_path())}", severity="warning", timeout=15)
