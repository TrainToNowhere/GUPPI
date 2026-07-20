"""Cleanup view (M5): run the suggestion pass, confirm or dismiss each one."""

from __future__ import annotations

import asyncio

import flet as ft

from workplanner.i18n import t
from workplanner.llm.client import LlmClient
from workplanner.services import cleanup as cleanup_service


class CleanupView:
    def __init__(self, page: ft.Page, client: LlmClient):
        self.page = page
        self.client = client
        self.suggestions: list[dict] | None = None
        self.error: str | None = None
        self.running = False
        self.column = ft.Column(
            expand=True,
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )
        self.control = ft.Container(self.column, padding=14, expand=True)

    def refresh(self) -> None:
        controls: list[ft.Control] = [
            ft.Row(
                [
                    ft.Text(t("cleanup.title"), size=16, weight=ft.FontWeight.BOLD, expand=True),
                    ft.OutlinedButton(
                        t("cleanup.run"),
                        icon=ft.Icons.CLEANING_SERVICES_OUTLINED,
                        disabled=self.running,
                        on_click=self._start,
                    ),
                ]
            ),
            ft.Text(t("cleanup.hint"), size=12, italic=True),
        ]
        if self.running:
            controls.append(
                ft.Row([ft.ProgressRing(width=14, height=14, stroke_width=2), ft.Text(t("cleanup.running"))])
            )
        elif self.error:
            controls.append(ft.Text(t("cleanup.failed", error=self.error), color=ft.Colors.ERROR))
        elif self.suggestions is not None:
            # An empty result is a good answer (lesson learned #6), not a failure.
            controls += (
                [self._card(s) for s in self.suggestions]
                if self.suggestions
                else [ft.Container(ft.Text(t("cleanup.empty"), italic=True), padding=20)]
            )
        self.column.controls = controls
        if self.column.page is not None:
            self.column.update()

    def _card(self, suggestion: dict) -> ft.Control:
        return ft.Card(
            ft.Container(
                ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Text(t(f"cleanup.kind.{suggestion['kind']}"), size=11, color=ft.Colors.TERTIARY),
                                ft.Text(suggestion["title"], weight=ft.FontWeight.W_500, expand=True),
                            ]
                        ),
                        ft.Text(suggestion["reason"], size=13),
                        ft.Row(
                            [
                                ft.TextButton(
                                    t("cleanup.keep"),
                                    on_click=lambda e, s=suggestion: self._dismiss(s),
                                ),
                                ft.FilledTonalButton(
                                    t("cleanup.archive"),
                                    icon=ft.Icons.ARCHIVE_OUTLINED,
                                    on_click=lambda e, s=suggestion: self._accept(s),
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.END,
                        ),
                    ],
                    tight=True,
                    spacing=6,
                ),
                padding=12,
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
