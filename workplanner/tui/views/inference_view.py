"""Inference dashboard: latency, throughput and retries per model and feature."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import DataTable, Static

from workplanner.i18n import t
from workplanner.services import inference


class InferenceView(Vertical):
    BINDINGS = [
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self) -> None:
        super().__init__(id="inference-view")

    def compose(self) -> ComposeResult:
        yield Static(t("inference.title"), classes="section")
        yield Static(t("inference.hint"), classes="hint")
        yield Static(t("inference.empty"), id="inference-empty", classes="empty hidden")
        yield DataTable(id="inference-table", zebra_stripes=True, cursor_type="row")
        yield Static(t("inference.recent"), id="recent-title", classes="section hidden")
        yield VerticalScroll(Static("", id="recent"), id="recent-box")

    async def on_mount(self) -> None:
        table = self.query_one("#inference-table", DataTable)
        table.add_columns(
            t("inference.model"),
            t("inference.feature"),
            t("inference.calls"),
            t("inference.avg_duration"),
            t("inference.throughput"),
            t("inference.retries"),
        )
        await self.refresh_view()

    def focus_list(self) -> None:
        self.query_one("#inference-table", DataTable).focus()

    async def refresh_view(self) -> None:
        rows = inference.summary()
        table = self.query_one("#inference-table", DataTable)
        table.clear()
        for row in rows:
            retries = str(row["retries"])
            table.add_row(
                row["model"],
                row["feature"],
                str(row["calls"]),
                f"{row['avg_ms'] / 1000:.1f} s",
                f"{row['tokens_per_second']:.1f}" if row["tokens_per_second"] else "–",
                f"[red]{retries}[/red]" if row["retries"] else retries,
            )
        self.query_one("#inference-empty").set_class(bool(rows), "hidden")
        table.set_class(not rows, "hidden")
        self.query_one("#recent-title").set_class(not rows, "hidden")
        self.query_one("#recent-box").set_class(not rows, "hidden")
        self.query_one("#recent", Static).update(self._recent_text() if rows else "")

    def _recent_text(self) -> str:
        lines = []
        for entry in inference.recent():
            line = (
                f"{entry.created_at.strftime('%d.%m. %H:%M')} · {entry.feature} · {entry.model} · "
                f"{entry.duration_ms / 1000:.1f} s"
            )
            if entry.validation_retries:
                line = f"[red]{line} · {t('inference.retries')}: {entry.validation_retries}[/red]"
            else:
                line = f"[dim]{line}[/dim]"
            lines.append(line)
        return "\n".join(lines)

    async def action_refresh_view(self) -> None:
        await self.refresh_view()
