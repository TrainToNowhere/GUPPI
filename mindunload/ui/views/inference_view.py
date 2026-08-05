"""The inference dashboard, built to `mockup/` from what the log actually holds.

Four pieces: today's headline numbers, traffic and latency over the last 24 h,
a model comparison, and the most recent requests.

What the mockup shows and this cannot: cost, GPU/VRAM/CPU load and
context-window occupancy. Nothing records those — inference here is local and
free, and the log stores latency, tokens and validation retries, not machine
telemetry. Rather than invent the missing tiles, the board leans on what is
measured: how long a model takes, how fast it writes, and how often it has to
be asked twice.
"""

from __future__ import annotations

import flet as ft

from mindunload.i18n import t
from mindunload.services import inference
from mindunload.ui import theme

CHART_HEIGHT = 210
TILE_WIDTH = 210
# Width the model column of the recent list gets. Bounded rather than free:
# without a limit the model pushes the request's feature out of its own row.
RECENT_MODEL_WIDTH = 130

# A model name is one unbreakable token — "hf.co/bartowski/Qwen_Qwen3.6-35B-
# A3B-GGUF:Q4_K_M" has no space to wrap at, so it runs straight out of its
# card. Every free-text cell on this board is therefore clipped to its line and
# carries the full value as a tooltip: the columns stay where they are, and
# nothing that was measured is lost — it is one hover away.
CLIPPED = {"max_lines": 1, "overflow": ft.TextOverflow.ELLIPSIS}


class InferenceView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.subtitle = t("inference.subtitle")
        self.body = ft.Column(
            [], spacing=theme.SPACE_4, scroll=ft.ScrollMode.AUTO, expand=True
        )
        self.control = ft.Container(
            self.body,
            padding=ft.padding.only(theme.SPACE_8, 0, theme.SPACE_8, theme.SPACE_8),
            expand=True,
        )

    def refresh(self) -> None:
        models = inference.by_model()
        if not models:
            self.body.controls = [theme.empty_state(t("inference.empty"))]
        else:
            self.body.controls = [
                self._tiles(inference.today_stats()),
                self._chart(inference.hourly()),
                ft.Row(
                    [self._model_table(models), self._recent()],
                    spacing=theme.SPACE_4,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                ),
            ]
        if self.body.page is not None:
            self.body.update()

    # --- headline numbers -------------------------------------------------

    def _tile(self, label: str, value: str, note: str, accent: bool = False) -> ft.Control:
        return ft.Container(
            ft.Column(
                [
                    theme.kicker(label, theme.TEXT_MUTED),
                    ft.Text(
                        value,
                        style=ft.TextStyle(
                            size=theme.SIZE_H3,
                            font_family=theme.FONT_HEADING,
                            color=theme.ACCENT if accent else theme.TEXT,
                            letter_spacing=theme.SIZE_H3 * theme.TRACK_HEADING,
                        ),
                    ),
                    theme.muted(note, size=theme.SIZE_META),
                ],
                spacing=theme.SPACE_2,
                tight=True,
            ),
            width=TILE_WIDTH,
            bgcolor=theme.SURFACE,
            border=ft.border.all(1, theme.NEUTRAL_900),
            border_radius=theme.RADIUS_MD + 2,
            padding=theme.SPACE_4,
        )

    def _tiles(self, stats: dict) -> ft.Control:
        delta = stats["calls_delta"]
        tps = stats["tokens_per_second"]
        return ft.Row(
            [
                self._tile(
                    t("inference.tile.calls"),
                    str(stats["calls"]),
                    t("inference.tile.calls.note", delta=f"{delta:+d}"),
                ),
                self._tile(
                    t("inference.tile.latency"),
                    _seconds(stats["avg_ms"]),
                    t("inference.tile.latency.note"),
                ),
                self._tile(
                    t("inference.tile.throughput"),
                    f"{tps:.0f} tok/s" if tps else "–",
                    t("inference.tile.throughput.note"),
                ),
                self._tile(
                    t("inference.tile.retries"),
                    str(stats["retries"]),
                    t("inference.tile.retries.note"),
                    accent=bool(stats["retries"]),
                ),
                self._tile(
                    t("inference.tile.models"),
                    str(stats["models"]),
                    t("inference.tile.models.note"),
                ),
            ],
            wrap=True,
            spacing=theme.SPACE_4,
            run_spacing=theme.SPACE_4,
        )

    # --- traffic over the day ---------------------------------------------

    def _chart(self, buckets: list[dict]) -> ft.Control:
        peak = max((b["calls"] for b in buckets), default=0)
        slowest = max((b["avg_ms"] for b in buckets), default=0)
        now_index = len(buckets) - 1

        groups = [
            ft.BarChartGroup(
                x=index,
                bar_rods=[
                    ft.BarChartRod(
                        from_y=0,
                        to_y=bucket["calls"],
                        width=14,
                        # The newest hour is the light step; the rest sit on the
                        # base accent, so "now" reads without a legend.
                        color=theme.ACCENT_400 if index == now_index else theme.ACCENT_600,
                        border_radius=theme.RADIUS_SM,
                        tooltip=t(
                            "inference.chart.tooltip",
                            hour=bucket["hour"].strftime("%H:%M"),
                            calls=bucket["calls"],
                            latency=_seconds(bucket["avg_ms"]),
                        ),
                    )
                ],
            )
            for index, bucket in enumerate(buckets)
        ]

        labels = [
            ft.ChartAxisLabel(
                value=index,
                label=ft.Text(
                    bucket["hour"].strftime("%H"),
                    style=ft.TextStyle(size=theme.SIZE_KICKER, color=theme.TEXT_FAINT),
                ),
            )
            for index, bucket in enumerate(buckets)
            if index % 6 == 0 or index == now_index
        ]

        chart = ft.BarChart(
            bar_groups=groups,
            max_y=max(peak, 1) * 1.15,
            interactive=True,
            tooltip_bgcolor=theme.NEUTRAL_800,
            bottom_axis=ft.ChartAxis(labels=labels, labels_size=22),
            left_axis=ft.ChartAxis(show_labels=False, labels_size=0),
            horizontal_grid_lines=ft.ChartGridLines(
                interval=max(1, round(max(peak, 1) / 3)), color=theme.NEUTRAL_900, width=1
            ),
            expand=True,
            height=CHART_HEIGHT,
        )

        head = ft.Row(
            [
                ft.Container(
                    ft.Row(
                        [
                            theme.heading(t("inference.chart.title"), theme.SIZE_H5),
                            theme.muted(t("inference.chart.window"), size=theme.SIZE_SMALL),
                        ],
                        spacing=theme.SPACE_3,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    expand=True,
                ),
                theme.muted(
                    t("inference.chart.peak", calls=peak, latency=_seconds(slowest)),
                    size=theme.SIZE_META,
                ),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        return theme.card(
            ft.Column([head, chart], spacing=theme.SPACE_4, tight=True), padding=theme.SPACE_4
        )

    # --- model comparison -------------------------------------------------

    def _model_table(self, rows: list[dict]) -> ft.Control:
        header = ft.Row(
            [
                ft.Container(theme.kicker(t("inference.model"), theme.TEXT_MUTED), expand=True),
                ft.Container(theme.kicker(t("inference.calls"), theme.TEXT_MUTED), width=60),
                ft.Container(
                    theme.kicker(t("inference.avg_duration"), theme.TEXT_MUTED), width=80
                ),
                ft.Container(
                    theme.kicker(t("inference.throughput"), theme.TEXT_MUTED), width=70
                ),
                ft.Container(theme.kicker(t("inference.retries"), theme.TEXT_MUTED), width=60),
            ],
            spacing=theme.SPACE_2,
        )
        body: list[ft.Control] = [header]
        for row in rows:
            body.append(
                ft.Container(
                    ft.Row(
                        [
                            ft.Container(
                                ft.Column(
                                    [
                                        ft.Text(
                                            row["model"],
                                            tooltip=row["model"],
                                            style=ft.TextStyle(
                                                size=theme.SIZE_SMALL, color=theme.TEXT
                                            ),
                                            **CLIPPED,
                                        ),
                                        theme.muted(
                                            ", ".join(row["features"][:3]),
                                            size=theme.SIZE_META,
                                            tooltip=", ".join(row["features"]),
                                            **CLIPPED,
                                        ),
                                    ],
                                    spacing=1,
                                    tight=True,
                                ),
                                expand=True,
                            ),
                            _cell(str(row["calls"]), 60),
                            _cell(_seconds(row["avg_ms"]), 80),
                            _cell(
                                f"{row['tokens_per_second']:.0f}"
                                if row["tokens_per_second"]
                                else "–",
                                70,
                            ),
                            _cell(
                                str(row["retries"]),
                                60,
                                color=theme.ERROR if row["retries"] else theme.TEXT_MUTED,
                            ),
                        ],
                        spacing=theme.SPACE_2,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.padding.symmetric(theme.SPACE_2, 0),
                )
            )
        return ft.Container(
            theme.card(
                ft.Column(
                    [theme.heading(t("inference.models.title"), theme.SIZE_H5)] + body,
                    spacing=theme.SPACE_2,
                    tight=True,
                ),
                padding=theme.SPACE_4,
            ),
            expand=True,
        )

    # --- recent requests --------------------------------------------------

    def _recent(self) -> ft.Control:
        rows: list[ft.Control] = [
            ft.Row(
                [
                    theme.heading(t("inference.recent"), theme.SIZE_H5),
                    ft.Container(width=6, height=6, bgcolor=theme.ACCENT, border_radius=999),
                    theme.muted(t("inference.recent.live"), size=theme.SIZE_META),
                ],
                spacing=theme.SPACE_2,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        ]
        for entry in inference.recent(limit=8):
            rows.append(
                ft.Row(
                    [
                        ft.Text(
                            entry.created_at.strftime("%H:%M"),
                            width=48,
                            style=ft.TextStyle(size=theme.SIZE_META, color=theme.TEXT_MUTED),
                        ),
                        ft.Container(
                            ft.Text(
                                entry.feature,
                                tooltip=entry.feature,
                                style=ft.TextStyle(size=theme.SIZE_SMALL, color=theme.TEXT),
                                **CLIPPED,
                            ),
                            expand=True,
                        ),
                        ft.Container(
                            theme.muted(
                                entry.model,
                                size=theme.SIZE_META,
                                tooltip=entry.model,
                                text_align=ft.TextAlign.RIGHT,
                                **CLIPPED,
                            ),
                            width=RECENT_MODEL_WIDTH,
                        ),
                        ft.Text(
                            _seconds(entry.duration_ms),
                            width=54,
                            text_align=ft.TextAlign.RIGHT,
                            style=ft.TextStyle(
                                size=theme.SIZE_META,
                                color=theme.ERROR
                                if entry.validation_retries
                                else theme.ACCENT_300,
                            ),
                        ),
                    ],
                    spacing=theme.SPACE_2,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )
        return ft.Container(
            theme.card(
                ft.Column(rows, spacing=theme.SPACE_3, tight=True), padding=theme.SPACE_4
            ),
            width=430,
        )


def _cell(value: str, width: int, color: str = theme.TEXT) -> ft.Control:
    return ft.Container(
        ft.Text(
            value,
            text_align=ft.TextAlign.RIGHT,
            style=ft.TextStyle(size=theme.SIZE_SMALL, color=color),
        ),
        width=width,
    )


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.1f} s" if ms else "–"
