"""Weekly cleanup: run the suggestion pass, then confirm or dismiss each one.

The AI only suggests — nothing is archived without a per-suggestion
confirmation (§5), so there is deliberately no "accept all".
"""

from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Static

from workplanner.i18n import t
from workplanner.llm.client import LlmClient
from workplanner.services import cleanup as cleanup_service


class CleanupView(Vertical):
    # Focusable so its "s" binding reaches the footer — the view has no list or
    # input that would otherwise take focus.
    can_focus = True

    BINDINGS = [
        ("s", "run", t("cleanup.run")),
    ]

    def __init__(self, client: LlmClient) -> None:
        super().__init__(id="cleanup-view")
        self.client = client
        self.suggestions: list[dict] | None = None
        self.error: str | None = None
        self.running = False

    def compose(self) -> ComposeResult:
        yield Static(t("cleanup.title"), classes="section")
        yield Static(t("cleanup.hint"), classes="hint")
        yield Static("", id="cleanup-status", classes="hint")
        yield VerticalScroll(id="suggestions")

    def on_mount(self) -> None:
        self._render_status()

    def focus_list(self) -> None:
        self.focus()

    async def refresh_view(self) -> None:
        self._render_status()

    def _render_status(self) -> None:
        status = self.query_one("#cleanup-status", Static)
        if self.running:
            status.update(t("cleanup.running"))
        elif self.error:
            status.update(f"[red]{t('cleanup.failed', error=self.error)}[/red]")
        elif self.suggestions is None:
            status.update(f"[dim]{t('cleanup.start.hint')}[/dim]")
        elif not self.suggestions:
            # An empty result is a good answer (lesson learned #6), not a failure.
            status.update(f"[dim]{t('cleanup.empty')}[/dim]")
        else:
            status.update("")

    async def _render_suggestions(self) -> None:
        container = self.query_one("#suggestions", VerticalScroll)
        await container.remove_children()
        for index, suggestion in enumerate(self.suggestions or []):
            await container.mount(
                Static(
                    f"[dim]{t('cleanup.kind.' + suggestion['kind'])}[/dim]  [b]{suggestion['title']}[/b]\n"
                    f"    {suggestion['reason']}",
                    classes="card",
                ),
                Horizontal(
                    Button(t("cleanup.archive"), id=f"cl-accept-{index}", variant="warning", compact=True),
                    Button(t("cleanup.keep"), id=f"cl-keep-{index}", compact=True),
                    classes="bubble-actions",
                ),
            )

    # --- actions -----------------------------------------------------------

    def action_run(self) -> None:
        if self.running:
            return
        self.running = True
        self.error = None
        self.run_worker(self._run(), exclusive=True)

    async def _run(self) -> None:
        self._render_status()
        try:
            # Local inference takes 30-90 s; never block the event loop.
            self.suggestions = await asyncio.to_thread(cleanup_service.suggest, self.client)
            cleanup_service.mark_run()
        except Exception as error:  # noqa: BLE001 — surfaced in the view, must not crash the app
            self.suggestions = None
            self.error = f"{type(error).__name__}: {error}"
        finally:
            self.running = False
        self._render_status()
        await self._render_suggestions()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if not button_id.startswith("cl-") or self.suggestions is None:
            return
        _, action, index = button_id.split("-", 2)
        suggestion = self.suggestions[int(index)]
        if action == "accept":
            cleanup_service.accept(suggestion["item_id"])
            self.notify(t("item.archived"))
        self.suggestions = [s for s in self.suggestions if s is not suggestion]
        self._render_status()
        await self._render_suggestions()
