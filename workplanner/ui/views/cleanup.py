"""Cleanup view (M5): run the suggestion pass, confirm or dismiss each one."""

from __future__ import annotations

import asyncio

import flet as ft

from workplanner.i18n import t
from workplanner.llm.client import LlmClient
from workplanner.services import cleanup as cleanup_service
from workplanner.ui import theme
from workplanner.ui.shell import PrimaryAction

CONTENT_WIDTH = 720


class CleanupView:
    def __init__(self, page: ft.Page, client: LlmClient):
        self.page = page
        self.client = client
        self.suggestions: list[dict] | None = None
        self.error: str | None = None
        self.running = False
        self.subtitle = t("cleanup.subtitle")
        self.primary_action = PrimaryAction(
            label=t("cleanup.run"),
            icon=ft.Icons.CLEANING_SERVICES_OUTLINED,
            on_click=self._start,
        )
        self.column = ft.Column(
            expand=True,
            spacing=theme.SPACE_2,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.START,
            width=CONTENT_WIDTH,
        )
        self.control = ft.Container(
            self.column,
            padding=ft.padding.only(theme.SPACE_6, 0, theme.SPACE_6, theme.SPACE_6),
            expand=True,
            alignment=ft.alignment.top_left,
        )

    def refresh(self) -> None:
        # The shell already carries the view's name; this row carries its action.
        controls: list[ft.Control] = [
            ft.Row(
                [
                    ft.Container(theme.muted(t("cleanup.hint")), expand=True),
                    theme.primary_button(
                        t("cleanup.run"),
                        icon=ft.Icons.CLEANING_SERVICES_OUTLINED,
                        disabled=self.running,
                        on_click=self._start,
                    ),
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Container(height=theme.SPACE_4),  # whitespace, not a rule
        ]
        if self.running:
            controls.append(
                ft.Row(
                    [
                        ft.ProgressRing(width=14, height=14, stroke_width=2, color=theme.ACCENT),
                        theme.muted(t("cleanup.running")),
                    ],
                    spacing=theme.SPACE_2,
                )
            )
        elif self.error:
            controls.append(
                ft.Text(t("cleanup.failed", error=self.error), color=theme.ERROR, size=theme.SIZE_SMALL)
            )
        elif self.suggestions is not None:
            # An empty result is a good answer (lesson learned #6), not a failure.
            controls += (
                [self._card(s) for s in self.suggestions]
                if self.suggestions
                else [theme.empty_state(t("cleanup.empty"))]
            )
        self.column.controls = controls
        if self.column.page is not None:
            self.column.update()

    def _card(self, suggestion: dict) -> ft.Control:
        return theme.card(
            ft.Column(
                [
                    theme.kicker(t(f"cleanup.kind.{suggestion['kind']}")),
                    ft.Text(
                        suggestion["title"],
                        size=theme.SIZE_TITLE,
                        font_family=theme.FONT_HEADING,
                    ),
                    theme.body(suggestion["reason"]),
                    ft.Row(
                        [
                            theme.ghost_button(
                                t("cleanup.keep"),
                                on_click=lambda e, s=suggestion: self._dismiss(s),
                            ),
                            theme.primary_button(
                                t("cleanup.archive"),
                                icon=ft.Icons.ARCHIVE_OUTLINED,
                                on_click=lambda e, s=suggestion: self._accept(s),
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.END,
                        spacing=theme.SPACE_2,
                    ),
                ],
                tight=True,
                spacing=theme.SPACE_2,
            )
        )

    # --- actions ----------------------------------------------------------

    def _start(self, e: ft.ControlEvent) -> None:
        self.running = True
        self.error = None
        self.refresh()
        self.page.run_task(self._run)

    async def _run(self) -> None:
        try:
            self.suggestions = await asyncio.to_thread(cleanup_service.suggest, self.client)
            cleanup_service.mark_run()
        except Exception as error:  # noqa: BLE001 — surfaced in the view, must not crash the app
            self.suggestions = None
            self.error = f"{type(error).__name__}: {error}"
        finally:
            self.running = False
        self.refresh()

    def _accept(self, suggestion: dict) -> None:
        cleanup_service.accept(suggestion["item_id"])
        self._dismiss(suggestion)
        self.page.open(ft.SnackBar(ft.Text(t("item.archived"))))

    def _dismiss(self, suggestion: dict) -> None:
        if self.suggestions is not None:
            self.suggestions = [s for s in self.suggestions if s is not suggestion]
        self.refresh()
