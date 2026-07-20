"""Inference dashboard (M5): latency, throughput and retries per model."""

from __future__ import annotations

import flet as ft

from workplanner.i18n import t
from workplanner.services import inference


class InferenceView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.column = ft.Column(
            expand=True,
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )
        self.control = ft.Container(self.column, padding=14, expand=True)

    def refresh(self) -> None:
        rows = inference.summary()
        controls: list[ft.Control] = [
            ft.Text(t("inference.title"), size=16, weight=ft.FontWeight.BOLD),
            ft.Text(t("inference.hint"), size=12, italic=True),
        ]
        if not rows:
            controls.append(ft.Container(ft.Text(t("inference.empty"), italic=True), padding=20))
        else:
            controls.append(self._table(rows))
            controls.append(ft.Text(t("inference.recent"), size=16, weight=ft.FontWeight.BOLD))
            controls.append(self._recent_list())
        self.column.controls = controls
        if self.column.page is not None:
            self.column.update()

    def _table(self, rows: list[dict]) -> ft.Control:
        return ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text(t("inference.model"))),
                ft.DataColumn(ft.Text(t("inference.feature"))),
                ft.DataColumn(ft.Text(t("inference.calls")), numeric=True),
                ft.DataColumn(ft.Text(t("inference.avg_duration")), numeric=True),
                ft.DataColumn(ft.Text(t("inference.throughput")), numeric=True),
                ft.DataColumn(ft.Text(t("inference.retries")), numeric=True),
            ],
            rows=[
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Text(row["model"])),
                        ft.DataCell(ft.Text(row["feature"])),
                        ft.DataCell(ft.Text(str(row["calls"]))),
                        ft.DataCell(ft.Text(f"{row['avg_ms'] / 1000:.1f} s")),
                        ft.DataCell(
                            ft.Text(
                                f"{row['tokens_per_second']:.1f}" if row["tokens_per_second"] else "–"
                            )
                        ),
                        ft.DataCell(
                            ft.Text(
                                str(row["retries"]),
                                color=ft.Colors.ERROR if row["retries"] else None,
                            )
                        ),
                    ]
                )
                for row in rows
            ],
        )

    def _recent_list(self) -> ft.Control:
        return ft.Column(
            [
                ft.Text(
                    f"{entry.created_at.strftime('%d.%m. %H:%M')} · {entry.feature} · {entry.model} · "
                    f"{entry.duration_ms / 1000:.1f} s"
                    + (f" · {t('inference.retries')}: {entry.validation_retries}" if entry.validation_retries else ""),
                    size=12,
                    color=ft.Colors.ERROR if entry.validation_retries else None,
                )
                for entry in inference.recent()
            ],
            tight=True,
            spacing=2,
        )
