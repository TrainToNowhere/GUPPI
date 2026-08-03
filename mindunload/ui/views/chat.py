"""Chat screen: capture input, mode selection, history, undo, retry.

UI details per lesson learned #10: auto-scroll on incoming answers and
timestamps bottom-right in every bubble.

The mode deliberately does NOT reset after a send. It used to fall back to
"capture", which meant a second question in a row was processed as a capture —
and the router, seeing a sentence about appointments, extracted an entry from
it. Questions creating entries "at random" was that reset, not the ask
pipeline (which cannot write at all). The selector keeps what was chosen, and
shows it.

Each mode keeps its own transcript. Captured entries, questions, reviews and
meetings are four different conversations that happen to share one input line;
read interleaved, none of them could be followed. Switching the selector
switches the transcript with it, and clearing only clears the mode on screen.

While an answer is being generated its tokens are shown as they arrive, from
the live buffer in services/stream.py.

A meeting is recorded from here too (the record button next to the mic). Its
bubble is the recording itself — playable, with the verbatim transcript folded
away underneath — and the answer to it is a wiki draft: editable in place, and
written to the wiki only when the user accepts it (services/meeting.py).
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import flet as ft

from mindunload.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage
from mindunload.i18n import t
from mindunload.services import capture as capture_service
from mindunload.services import meeting as meeting_service
from mindunload.services import stream
from mindunload.services.voice import VoiceCapture, VoiceUnavailable
from mindunload.ui import theme

# Repaint cadence for a streaming answer. Fast enough to read as typing, slow
# enough that a repaint per token never happens.
STREAM_POLL_SECONDS = 0.2

BUBBLE_WIDTH = 520

# Delays between the passes that pin a rebuilt transcript to its end. Spread
# out rather than tight: the last one has to be after the slowest Markdown
# block has settled.
SCROLL_SETTLE_SECONDS = (0.0, 0.15, 0.4, 0.9, 1.6)

# A one-pixel sentinel pinned after the last bubble. Changing its height is a
# content change, which is what re-triggers the list's auto-scroll.
END_ANCHOR = "chat-end"

# How often the running-time of a meeting recording is redrawn.
CLOCK_TICK_SECONDS = 1.0

# Rows the draft editor shows without scrolling. A condensed meeting is a page,
# not a line — a four-row box would make editing it a chore.
DRAFT_MIN_LINES = 12
DRAFT_MAX_LINES = 30


def format_clock(seconds: float) -> str:
    """Seconds as mm:ss (h:mm:ss past the hour) — a recording's length."""
    total = int(seconds)
    if total >= 3600:
        return f"{total // 3600}:{total // 60 % 60:02d}:{total % 60:02d}"
    return f"{total // 60}:{total % 60:02d}"


class ChatView:
    def __init__(self, page: ft.Page):
        self.page = page
        # A local recorder for the mic button — independent of the global
        # push-to-talk hotkey, which many desktops (Wayland) block.
        self.voice = VoiceCapture(
            on_captured=self._on_voice_captured, on_error=self._on_voice_error
        )
        # The meeting recorder is the same machinery with two differences: the
        # audio is kept, and the capture is a MEETING — so it is summarized into
        # a wiki draft instead of parsed for entries.
        self.meeting = VoiceCapture(
            on_captured=self._on_voice_captured,
            on_error=self._on_voice_error,
            mode=CaptureMode.MEETING,
            keep_audio=True,
        )
        self._voice_message: str | None = None
        self._clock_running = False
        # Draft edits, per chat message: the view is rebuilt whenever the worker
        # finishes anything, and an edit in progress must survive that.
        self._drafts: dict[int, dict[str, str]] = {}
        # One Audio control per played recording, kept in the page overlay.
        self._players: dict[int, ft.Audio] = {}
        self._play_buttons: dict[int, ft.IconButton] = {}
        self._playing: int | None = None
        # The bubble currently receiving live tokens, if any.
        self._stream_capture_id: int | None = None
        self._stream_text: ft.Text | None = None
        self._stream_task_started = False
        self._refreshed_for: int | None = None  # capture the loop already rebuilt for
        self.messages = ft.ListView(
            expand=True,
            spacing=theme.SPACE_3,
            padding=ft.padding.symmetric(theme.SPACE_2, theme.SPACE_6),
            # auto_scroll is the only thing that actually moves this list in
            # flet 0.28 — scroll_to() returns cleanly and does nothing. It fires
            # on every content change, so _scroll_to_end nudges the anchor below
            # once the answers have settled to get a second, correct jump.
            auto_scroll=True,
        )
        self.mode_dd = theme.dropdown(
            label=t("chat.mode"),
            value=CaptureMode.CAPTURE.value,
            width=170,
            options=[
                ft.dropdown.Option(mode.value, t(f"chat.mode.{mode.value}"))
                for mode in CaptureMode
            ],
            on_change=self._mode_changed,
        )
        self.input_tf = theme.text_field(
            hint_text=t("chat.input.hint"),
            expand=True,
            multiline=True,
            min_lines=1,
            max_lines=4,
            shift_enter=True,
            on_submit=self._send,
        )
        self.mic_btn = ft.IconButton(
            ft.Icons.MIC_NONE,
            icon_size=18,
            icon_color=theme.NEUTRAL_400,
            tooltip=t("chat.voice"),
            on_click=self._toggle_voice,
        )
        self.meeting_btn = ft.IconButton(
            ft.Icons.FIBER_MANUAL_RECORD,
            icon_size=18,
            icon_color=theme.NEUTRAL_400,
            tooltip=t("meeting.record"),
            on_click=self._toggle_meeting,
        )
        # Sits above the composer while a meeting runs: an open microphone is
        # not something to leave to a button's colour.
        self.meeting_status = theme.muted("", size=theme.SIZE_META)
        self.meeting_status_row = ft.Container(
            ft.Row(
                [
                    ft.Container(width=8, height=8, bgcolor=theme.ERROR, border_radius=999),
                    self.meeting_status,
                ],
                spacing=theme.SPACE_2,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.padding.only(theme.SPACE_6, 0, theme.SPACE_6, 0),
            visible=False,
        )
        send_btn = ft.IconButton(
            ft.Icons.SEND,
            icon_size=18,
            icon_color=theme.ACCENT,
            tooltip=t("chat.send"),
            on_click=self._send,
        )
        self.control = ft.Column(
            [
                ft.Container(
                    ft.Row(
                        [
                            self.mode_dd,
                            theme.secondary_button(
                                t("chat.clear"),
                                icon=ft.Icons.DELETE_SWEEP_OUTLINED,
                                on_click=self._confirm_clear,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                        spacing=theme.SPACE_3,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.padding.only(theme.SPACE_6, 0, theme.SPACE_6, 0),
                ),
                self.messages,
                self.meeting_status_row,
                # The composer is set off by its own space, not by a rule.
                ft.Container(
                    ft.Row(
                        [self.input_tf, self.mic_btn, self.meeting_btn, send_btn],
                        spacing=theme.SPACE_2,
                        vertical_alignment=ft.CrossAxisAlignment.END,
                    ),
                    padding=ft.padding.only(
                        theme.SPACE_6, theme.SPACE_4, theme.SPACE_6, theme.SPACE_6
                    ),
                ),
            ],
            expand=True,
            spacing=0,
        )

    @property
    def mode(self) -> CaptureMode:
        return CaptureMode(self.mode_dd.value)

    def _mode_changed(self, e: ft.ControlEvent) -> None:
        """Another mode is another conversation — show it."""
        self.refresh()

    def _render_mode_options(self) -> None:
        """Every mode carries what arrived in it while you were elsewhere.

        On the selector rather than beside it: the count belongs to the mode it
        counts, and "Fragen (2)" in the list you switch with is read on the way
        to the answer, not looked for afterwards.
        """
        counts = capture_service.unseen_counts()
        self.mode_dd.options = [
            ft.dropdown.Option(
                mode.value,
                t(f"chat.mode.{mode.value}")
                + (f"  ({counts.get(mode, 0)})" if counts.get(mode) else ""),
            )
            for mode in CaptureMode
        ]
        if self.mode_dd.page is not None:
            self.mode_dd.update()

    def refresh(self) -> None:
        # Looking at a transcript is reading it — the badge of the mode on
        # screen is cleared before the counts are drawn.
        capture_service.mark_seen(self.mode)
        rows: list[ft.Control] = []
        self._stream_capture_id = None  # re-established by the bubbles below
        self._stream_text = None
        history = capture_service.history(mode=self.mode)
        for capture, message in history:
            rows.append(self._user_bubble(capture))
            rows.append(self._response_bubble(capture, message))
        if not history:
            # An empty transcript must read as "this mode is empty", not as a
            # chat that failed to load.
            rows.append(
                ft.Container(
                    theme.muted(t("chat.empty", mode=t(f"chat.mode.{self.mode.value}"))),
                    padding=ft.padding.symmetric(theme.SPACE_6, theme.SPACE_6),
                    alignment=ft.alignment.center,
                )
            )
        rows.append(ft.Container(key=END_ANCHOR, height=1))
        self._render_mode_options()
        self.messages.controls = rows
        if self.messages.page is not None:
            self.messages.update()
        # Scheduled unconditionally: the shell calls refresh() before it hangs
        # the view in the page, so on the first visit the list is not attached
        # yet — scheduling only when it was is exactly why opening the chat
        # never reached the end. The task waits for the attachment itself.
        self.page.run_task(self._scroll_to_end)
        if not self._stream_task_started:
            self._stream_task_started = True
            self.page.run_task(self._stream_loop)

    async def _scroll_to_end(self) -> None:
        """Pin the transcript to its newest entry, after layout has run.

        Repeated on purpose: a long answer is Markdown, and a Markdown block
        only reports its real height once it has been laid out. The list's own
        jump happens before that, so it lands on the height the transcript had
        *before* those blocks grew — which is why opening the chat used to stop
        partway down. Each nudge here is a content change, so the list scrolls
        again against the heights it knows by then.
        """
        for delay in SCROLL_SETTLE_SECONDS:
            await asyncio.sleep(delay)
            if self.messages.page is None:
                continue  # not attached yet — a later pass will land
            try:
                anchor = self.messages.controls[-1]
                anchor.height = 2 if anchor.height == 1 else 1
                self.messages.update()
            except Exception:  # noqa: BLE001 — a missed scroll must not break the view
                logging.getLogger(__name__).debug("scroll to end failed", exc_info=True)
                return

    # --- clearing ---------------------------------------------------------

    def _confirm_clear(self, e: ft.ControlEvent) -> None:
        """Clearing is not undoable, so it asks first — and says what survives."""
        dialog = ft.AlertDialog(
            modal=True,
            bgcolor=theme.SURFACE,
            surface_tint_color=ft.Colors.TRANSPARENT,
            elevation=0,
            shape=ft.RoundedRectangleBorder(radius=theme.RADIUS_LG),
            title=theme.heading(
                t("chat.clear.title", mode=t(f"chat.mode.{self.mode.value}"))
            ),
            content=ft.Container(theme.muted(t("chat.clear.body")), width=380),
            actions=[
                theme.ghost_button(
                    t("action.cancel"), on_click=lambda _: self.page.close(dialog)
                ),
                theme.primary_button(
                    t("chat.clear.confirm"), on_click=lambda _: self._clear(dialog)
                ),
            ],
            actions_padding=ft.padding.only(
                theme.SPACE_4, 0, theme.SPACE_4, theme.SPACE_4
            ),
        )
        self.page.open(dialog)

    def _clear(self, dialog: ft.AlertDialog) -> None:
        removed = capture_service.clear_history(self.mode)
        self.page.close(dialog)
        self.refresh()
        self.page.open(ft.SnackBar(ft.Text(t("chat.clear.done", n=removed))))

    # --- bubbles ---------------------------------------------------------

    def _timestamp(self, value) -> ft.Control:
        return ft.Text(
            value.strftime("%d.%m. %H:%M"),
            size=theme.SIZE_KICKER,
            color=theme.TEXT_FAINT,
        )

    def _bubble(
        self,
        content: list[ft.Control],
        timestamp,
        right: bool,
        bgcolor: str,
        border_color: str = theme.NEUTRAL_800,
    ) -> ft.Control:
        body = ft.Column(
            content
            + [
                ft.Row([self._timestamp(timestamp)], alignment=ft.MainAxisAlignment.END)
            ],
            tight=True,
            spacing=theme.SPACE_1,
        )
        return ft.Row(
            [
                ft.Container(
                    body,
                    bgcolor=bgcolor,
                    border=ft.border.all(1, border_color),
                    border_radius=theme.RADIUS_MD,
                    padding=theme.SPACE_3,
                    width=BUBBLE_WIDTH,
                )
            ],
            alignment=ft.MainAxisAlignment.END if right else ft.MainAxisAlignment.START,
        )

    def _user_bubble(self, capture: Capture) -> ft.Control:
        # Own turns take a deep accent step — a tint from the ramp, not a flood.
        content: list[ft.Control] = (
            self._recording_content(capture)
            if capture.audio_path
            else [ft.Text(capture.raw_text, color=theme.ACCENT_200, size=theme.SIZE_SMALL)]
        )
        return self._bubble(
            content,
            capture.created_at,
            right=True,
            bgcolor=theme.ACCENT_900,
            border_color=theme.ACCENT_800,
        )

    def _recording_content(self, capture: Capture) -> list[ft.Control]:
        """A recording reads as a voice note: play button, name, length — and
        the verbatim transcript folded away, because it is the raw material of
        the summary, not something to read every time the chat is opened."""
        play = ft.IconButton(
            ft.Icons.PLAY_ARROW,
            icon_size=20,
            icon_color=theme.ACCENT_200,
            tooltip=t("meeting.play"),
            on_click=lambda e, cid=capture.id: self._toggle_playback(cid),
        )
        self._play_buttons[capture.id] = play
        head = ft.Row(
            [
                play,
                ft.Column(
                    [
                        ft.Text(t("meeting.note"), size=theme.SIZE_SMALL, color=theme.ACCENT_200),
                        theme.muted(
                            format_clock(capture.audio_seconds or 0), size=theme.SIZE_META
                        ),
                    ],
                    spacing=0,
                    tight=True,
                    expand=True,
                ),
                ft.Icon(ft.Icons.GRAPHIC_EQ, size=18, color=theme.ACCENT_500),
            ],
            spacing=theme.SPACE_2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        transcript = ft.ExpansionTile(
            title=theme.muted(t("meeting.transcript"), size=theme.SIZE_META),
            controls=[
                ft.Container(
                    ft.Text(capture.raw_text, size=theme.SIZE_META, selectable=True),
                    padding=ft.padding.only(bottom=theme.SPACE_2),
                )
            ],
            tile_padding=ft.padding.all(0),
            controls_padding=ft.padding.all(0),
            collapsed_bgcolor=ft.Colors.TRANSPARENT,
            bgcolor=ft.Colors.TRANSPARENT,
        )
        return [head, transcript]

    def _response_bubble(
        self, capture: Capture, message: ChatMessage | None
    ) -> ft.Control:
        timestamp = capture.processed_at or capture.created_at
        if capture.status in (CaptureStatus.PENDING, CaptureStatus.PROCESSING):
            content: list[ft.Control] = [
                ft.Row(
                    [
                        ft.ProgressRing(width=14, height=14, stroke_width=2, color=theme.ACCENT),
                        theme.muted(t("chat.processing")),
                    ],
                    spacing=theme.SPACE_2,
                )
            ]
            if capture.status == CaptureStatus.PROCESSING:
                # Live tokens render as plain text: growing Markdown flickers,
                # because every unclosed ** or list item is re-laid-out as the
                # next chunk completes it. The finished answer below is Markdown.
                self._stream_capture_id = capture.id
                self._stream_text = ft.Text(
                    stream.get(capture.id), selectable=True, size=theme.SIZE_SMALL
                )
                content.insert(0, self._stream_text)
            return self._bubble(
                content, timestamp, right=False, bgcolor=theme.SURFACE
            )

        if capture.status == CaptureStatus.FAILED:
            content = [
                ft.Text(
                    t("chat.failed", error=capture.error_message or "?"),
                    color=theme.ERROR,
                    size=theme.SIZE_SMALL,
                ),
                ft.Row(
                    [
                        theme.ghost_button(
                            t("chat.retry"),
                            icon=ft.Icons.REFRESH,
                            on_click=lambda e, cid=capture.id: self._retry(cid),
                        )
                    ]
                ),
            ]
            return self._bubble(
                content,
                timestamp,
                right=False,
                bgcolor=theme.ERROR_DEEP,
                border_color="#5c3740",
            )

        # DONE
        summary = message.summary_json if message else {}
        if summary.get("meeting") and message is not None:
            return self._bubble(
                self._draft_editor(message, summary), timestamp, right=False, bgcolor=theme.SURFACE
            )
        content = self._summary_lines(summary)
        has_changes = bool(summary.get("created") or summary.get("applied"))
        if has_changes and not summary.get("undone") and message is not None:
            content.append(
                ft.Row(
                    [
                        theme.ghost_button(
                            t("action.undo"),
                            icon=ft.Icons.UNDO,
                            on_click=lambda e, mid=message.id: self._undo(mid),
                        )
                    ]
                )
            )
        return self._bubble(content, timestamp, right=False, bgcolor=theme.SURFACE)

    # --- meeting draft ------------------------------------------------------

    def _draft_editor(self, message: ChatMessage, summary: dict) -> list[ft.Control]:
        """The condensed meeting, editable, with the button that files it.

        The text lives in the fields, not in a Markdown block: what the model
        misheard is corrected here, and only what stands here when the button is
        pressed goes into the wiki.
        """
        draft = self._drafts.get(message.id) or dict(summary["meeting"])
        accepted_id = summary.get("accepted_item_id")

        title_tf = theme.text_field(label=t("meeting.draft.title"), value=draft.get("title", ""))
        text_tf = theme.text_field(
            value=draft.get("text", ""),
            multiline=True,
            min_lines=DRAFT_MIN_LINES,
            max_lines=DRAFT_MAX_LINES,
        )

        def remember(_: ft.ControlEvent) -> None:
            self._drafts[message.id] = {
                "title": title_tf.value or "",
                "text": text_tf.value or "",
            }

        title_tf.on_change = remember
        text_tf.on_change = remember
        # Persisted on blur rather than per keystroke: a draft is a page, and a
        # write per typed character would be a write per typed character.
        title_tf.on_blur = lambda e, mid=message.id: self._save_draft(mid)
        text_tf.on_blur = lambda e, mid=message.id: self._save_draft(mid)

        rows: list[ft.Control] = [
            theme.kicker(t("meeting.draft")),
            title_tf,
            text_tf,
            ft.Row(
                [
                    theme.primary_button(
                        t("meeting.accept.again") if accepted_id else t("meeting.accept"),
                        icon=ft.Icons.MENU_BOOK_OUTLINED,
                        on_click=lambda e, mid=message.id: self._accept_draft(mid),
                    )
                ],
                alignment=ft.MainAxisAlignment.END,
            ),
        ]
        if accepted_id:
            rows.insert(
                0,
                theme.muted(t("meeting.accepted", title=draft.get("title", "")), size=theme.SIZE_META),
            )
        return rows

    def _save_draft(self, message_id: int) -> None:
        draft = self._drafts.get(message_id)
        if draft is not None:
            meeting_service.save_draft(message_id, draft.get("title"), draft.get("text"))

    def _accept_draft(self, message_id: int) -> None:
        draft = self._drafts.get(message_id) or {}
        item = meeting_service.accept(message_id, draft.get("title"), draft.get("text"))
        if item is None:
            self.page.open(ft.SnackBar(ft.Text(t("meeting.accept.empty"))))
            return
        self._drafts.pop(message_id, None)  # the stored draft is the truth from here on
        self.refresh()
        self.page.open(ft.SnackBar(ft.Text(t("meeting.accepted", title=item.title))))

    def _summary_lines(self, summary: dict) -> list[ft.Control]:
        lines: list[ft.Control] = []
        created = summary.get("created", [])
        applied = summary.get("applied", [])
        unresolved = summary.get("unresolved", [])
        answer = summary.get("answer")
        if answer:
            # ASK answers are plain text, REVIEW/briefing may be Markdown.
            lines.append(theme.markdown(answer))
        if created:
            lines.append(theme.kicker(t("chat.created")))
            for entry in created:
                lines.append(
                    ft.Text(
                        f"• {t('item.type.' + entry['type'])}: {entry['title']}",
                        size=theme.SIZE_SMALL,
                    )
                )
        if applied:
            lines.append(theme.kicker(t("chat.applied")))
            for change in applied:
                lines.append(
                    ft.Text(
                        f"• {change.get('reason') or change['action']}",
                        size=theme.SIZE_SMALL,
                    )
                )
        if unresolved:
            lines.append(theme.kicker(t("chat.unresolved", n=len(unresolved)), color=theme.TEXT_MUTED))
            for reason in unresolved:
                lines.append(theme.muted(f"• {reason}", size=theme.SIZE_META))
        if not answer and not created and not applied and not unresolved:
            # honest no-op (lesson learned #5); undo button is hidden then
            lines.append(theme.muted(t("chat.noop")))
        if summary.get("undone"):
            lines.append(theme.muted(t("chat.undone"), size=theme.SIZE_META))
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
            self._stream_text.update()  # auto_scroll follows the growing answer

    # --- actions -----------------------------------------------------------

    def _send(self, e: ft.ControlEvent) -> None:
        text = (self.input_tf.value or "").strip()
        if not text:
            return
        # The mode is taken as chosen and left as chosen — see the module note.
        capture_service.enqueue(text, self.mode)
        self.input_tf.value = ""
        self.refresh()
        if self.input_tf.page is not None:
            self.input_tf.focus()
        self.page.update()

    # --- voice (mic button) -----------------------------------------------

    def _toggle_voice(self, e: ft.ControlEvent) -> None:
        if self.voice.recording:
            self.voice.finish_recording()  # transcription + enqueue run in the background
            self._set_mic(recording=False)
            self.page.open(ft.SnackBar(ft.Text(t("voice.transcribing"))))
            return
        # Dictation is typing by voice, so it lands where typing would: in the
        # mode on screen. Anything else would drop the sentence into a
        # transcript the user is not looking at.
        self.voice.mode = self.mode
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
        self.mic_btn.icon_color = theme.ERROR if recording else theme.NEUTRAL_400
        self.mic_btn.tooltip = t("chat.voice.stop") if recording else t("chat.voice")
        if self.mic_btn.page is not None:
            self.mic_btn.update()

    # --- meeting recording --------------------------------------------------

    def _toggle_meeting(self, e: ft.ControlEvent) -> None:
        if self.meeting.recording:
            self.meeting.finish_recording()  # transcription + enqueue run in the background
            self._set_meeting_button(recording=False)
            self.meeting_status.value = t("meeting.transcribing")
            self.meeting_status_row.update()
            return
        try:
            self.meeting.begin_recording()
        except VoiceUnavailable as error:
            self.page.open(ft.SnackBar(ft.Text(t("voice.unavailable", error=error))))
            return
        # A meeting belongs in the meeting transcript, and that is where its
        # draft will appear — so the chat goes there now, not once the
        # recording is done and the user wonders where it went.
        self.mode_dd.value = CaptureMode.MEETING.value
        if self.mode_dd.page is not None:
            self.mode_dd.update()
        self.refresh()
        self._set_meeting_button(recording=True)
        if not self._clock_running:
            self._clock_running = True
            self.page.run_task(self._clock_loop)

    def _set_meeting_button(self, recording: bool) -> None:
        self.meeting_btn.icon = (
            ft.Icons.STOP_CIRCLE if recording else ft.Icons.FIBER_MANUAL_RECORD
        )
        self.meeting_btn.icon_color = theme.ERROR if recording else theme.NEUTRAL_400
        self.meeting_btn.tooltip = (
            t("meeting.record.stop") if recording else t("meeting.record")
        )
        self.meeting_status_row.visible = True
        self.meeting_status.value = t(
            "meeting.recording", clock=format_clock(self.meeting.elapsed_seconds)
        )
        if self.meeting_btn.page is not None:
            self.meeting_btn.update()
            self.meeting_status_row.update()

    async def _clock_loop(self) -> None:
        """Count the recording up while it runs, then leave the status line to
        the transcription message and clear it once that is through."""
        try:
            while self.meeting.recording:
                self.meeting_status.value = t(
                    "meeting.recording", clock=format_clock(self.meeting.elapsed_seconds)
                )
                if self.meeting_status.page is not None:
                    self.meeting_status.update()
                await asyncio.sleep(CLOCK_TICK_SECONDS)
        finally:
            self._clock_running = False

    def _hide_meeting_status(self) -> None:
        self.meeting_status_row.visible = False
        if self.meeting_status_row.page is not None:
            self.meeting_status_row.update()

    # --- playback -----------------------------------------------------------

    def _toggle_playback(self, capture_id: int) -> None:
        """Play the recording of a bubble, or pause the one that is running.

        The Audio control is created on first play and kept in the page overlay:
        building one per bubble on every refresh would load every recording of
        the transcript into memory to show a list.
        """
        if self._playing == capture_id:
            player = self._players.get(capture_id)
            if player is not None:
                player.pause()
            self._set_play_icon(capture_id, playing=False)
            self._playing = None
            return

        if self._playing is not None:
            previous = self._players.get(self._playing)
            if previous is not None:
                previous.pause()
            self._set_play_icon(self._playing, playing=False)
            self._playing = None

        player = self._players.get(capture_id)
        if player is None:
            path = self._audio_path(capture_id)
            if path is None:
                self.page.open(ft.SnackBar(ft.Text(t("meeting.missing_audio"))))
                return
            player = ft.Audio(
                src=path,
                autoplay=False,
                on_state_changed=lambda e, cid=capture_id: self._playback_state(cid, e),
            )
            self._players[capture_id] = player
            self.page.overlay.append(player)
            self.page.update()
            player.play()
        else:
            # An hour-long meeting must not start over because it was paused to
            # write something down.
            player.resume()
        self._playing = capture_id
        self._set_play_icon(capture_id, playing=True)

    @staticmethod
    def _audio_path(capture_id: int) -> str | None:
        capture = capture_service.get(capture_id)
        if capture is None or not capture.audio_path:
            return None
        return capture.audio_path if Path(capture.audio_path).exists() else None

    def _playback_state(self, capture_id: int, e: ft.ControlEvent) -> None:
        if str(e.data).lower() != "completed":
            return
        self._set_play_icon(capture_id, playing=False)
        if self._playing == capture_id:
            self._playing = None

    def _set_play_icon(self, capture_id: int, playing: bool) -> None:
        button = self._play_buttons.get(capture_id)
        if button is None:
            return
        button.icon = ft.Icons.PAUSE if playing else ft.Icons.PLAY_ARROW
        button.tooltip = t("meeting.pause") if playing else t("meeting.play")
        if button.page is not None:
            button.update()

    def _on_voice_captured(self) -> None:
        """Called from the transcription thread once a dictation is enqueued."""
        self.page.run_task(self._refresh_async)

    def _on_voice_error(self, message: str) -> None:
        """Called from the transcription thread when nothing usable came back."""
        self._voice_message = message
        self.page.run_task(self._show_voice_message)

    async def _refresh_async(self) -> None:
        # A finished transcription is the end of the meeting status line — but
        # only if the user has not already started the next recording.
        if not self.meeting.recording:
            self._hide_meeting_status()
        self.refresh()

    async def _show_voice_message(self) -> None:
        if not self.meeting.recording:
            self._hide_meeting_status()
        if self._voice_message is not None:
            self.page.open(ft.SnackBar(ft.Text(self._voice_message)))
            self._voice_message = None

    def _retry(self, capture_id: int) -> None:
        capture_service.retry(capture_id)
        self.refresh()

    def _undo(self, message_id: int) -> None:
        capture_service.undo(message_id)
        self.refresh()
        self.page.open(ft.SnackBar(ft.Text(t("chat.undone"))))
