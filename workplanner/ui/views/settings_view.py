"""Settings screen: language, Ollama URL, models, briefing, voice, export/import."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable

import flet as ft

from workplanner.i18n import t
from workplanner.services import ollama_check
from workplanner.services import settings as settings_service
from workplanner.services import transfer

log = logging.getLogger(__name__)


class SettingsView:
    def __init__(self, page: ft.Page, on_saved: Callable[[], None]):
        self.page = page
        self.on_saved = on_saved
        # Pickers live in the page overlay and must be registered exactly once,
        # unlike the form itself, which is rebuilt on every refresh().
        self.export_picker = ft.FilePicker(on_result=self._export_result)
        self.import_picker = ft.FilePicker(on_result=self._import_result)
        page.overlay.extend([self.export_picker, self.import_picker])
        self.control = ft.Container(padding=20, expand=True)
        self._build()

    def refresh(self) -> None:
        # Rebuild so a model pulled while the app runs shows up in the lists.
        self._build()
        if self.control.page is not None:
            self.control.update()

    def _model_dropdown(
        self, key: str, installed: list[str], current: str, empty_option: str | None = None
    ) -> ft.Dropdown:
        """Pick from the installed models; a configured but missing model stays selectable."""
        options = [ft.dropdown.Option("", empty_option)] if empty_option else []
        names = list(installed)
        if current and current not in names:
            # Never silently drop a configured model just because it is not pulled.
            names.append(current)
        options += [ft.dropdown.Option(name) for name in names]
        return ft.Dropdown(label=t(f"settings.{key}"), value=current, options=options)

    def _build(self) -> None:
        values = settings_service.all_with_defaults()
        installed = ollama_check.list_models(values.get("ollama_base_url") or "http://localhost:11434")
        self.language_dd = ft.Dropdown(
            label=t("settings.language"),
            value=values.get("language") or "de",
            options=[
                ft.dropdown.Option("de", t("settings.language.de")),
                ft.dropdown.Option("en", t("settings.language.en")),
            ],
        )
        self.ollama_url_tf = ft.TextField(label=t("settings.ollama_base_url"), value=values.get("ollama_base_url") or "")
        self.model_router_dd = self._model_dropdown(
            "model_router", installed, values.get("model_router") or "", empty_option=t("settings.model_router.empty")
        )
        self.model_standard_dd = self._model_dropdown("model_standard", installed, values.get("model_standard") or "")
        self.model_quality_dd = self._model_dropdown("model_quality", installed, values.get("model_quality") or "")
        models_hint = t("settings.models.hint") if installed else t("settings.models.unreachable")
        self.briefing_tf = ft.TextField(label=t("settings.briefing_time"), value=values.get("briefing_time") or "")
        self.voice_sw = ft.Switch(
            label=t("settings.voice_enabled"), value=(values.get("voice_enabled") or "").lower() == "true"
        )
        self.voice_hotkey_tf = ft.TextField(
            label=t("settings.voice_hotkey"),
            value=values.get("voice_hotkey") or "",
            hint_text=t("settings.voice_hotkey.hint"),
        )
        self.whisper_model_tf = ft.TextField(
            label=t("settings.whisper_model"), value=values.get("whisper_model") or ""
        )

        transfer_row = ft.Row(
            [
                ft.OutlinedButton(t("settings.export"), icon=ft.Icons.UPLOAD_FILE, on_click=self._pick_export),
                ft.OutlinedButton(t("settings.import"), icon=ft.Icons.DOWNLOAD, on_click=self._pick_import),
            ]
        )

        self.control.content = (
            ft.Column(
                [
                    self.language_dd,
                    ft.Text(t("settings.language.restart"), size=12, italic=True),
                    self.ollama_url_tf,
                    ft.Text(models_hint, size=12, italic=True),
                    self.model_router_dd,
                    self.model_standard_dd,
                    self.model_quality_dd,
                    self.briefing_tf,
                    ft.Divider(),
                    self.voice_sw,
                    self.voice_hotkey_tf,
                    self.whisper_model_tf,
                    ft.Text(t("settings.voice.extras"), size=12, italic=True),
                    ft.Divider(),
                    ft.Text(t("settings.transfer"), weight=ft.FontWeight.BOLD),
                    ft.Text(t("settings.transfer.hint"), size=12, italic=True),
                    transfer_row,
                    ft.Divider(),
                    ft.FilledButton(t("action.save"), on_click=self._save),
                ],
                width=480,
                spacing=14,
                scroll=ft.ScrollMode.AUTO,
            )
        )

    # --- export / import --------------------------------------------------

    def _pick_export(self, e: ft.ControlEvent) -> None:
        self.export_picker.save_file(
            dialog_title=t("settings.export"),
            file_name=f"workplanner-{datetime.now():%Y-%m-%d}.json",
            allowed_extensions=["json"],
        )

    def _pick_import(self, e: ft.ControlEvent) -> None:
        self.import_picker.pick_files(
            dialog_title=t("settings.import"), allowed_extensions=["json"], allow_multiple=False
        )

    def _export_result(self, e: ft.FilePickerResultEvent) -> None:
        if not e.path:
            return  # cancelled
        try:
            count = transfer.export_to_file(e.path)
        except OSError as error:
            log.exception("export failed")
            self.page.open(ft.SnackBar(ft.Text(t("settings.transfer.failed", error=error))))
            return
        self.page.open(ft.SnackBar(ft.Text(t("settings.export.done", n=count, path=e.path))))

    def _import_result(self, e: ft.FilePickerResultEvent) -> None:
        if not e.files:
            return  # cancelled
        try:
            report = transfer.import_from_file(e.files[0].path)
        except (OSError, ValueError) as error:
            log.exception("import failed")
            self.page.open(ft.SnackBar(ft.Text(t("settings.transfer.failed", error=error))))
            return
        self.page.open(
            ft.SnackBar(
                ft.Text(
                    t(
                        "settings.import.done",
                        n=report.items,
                        links=report.links,
                        shopping=report.skipped_shopping,
                        invalid=report.skipped_invalid,
                    )
                )
            )
        )
        self.on_saved()

    def _save(self, e: ft.ControlEvent) -> None:
        settings_service.set("language", self.language_dd.value)
        settings_service.set("ollama_base_url", (self.ollama_url_tf.value or "").strip())
        settings_service.set("model_router", (self.model_router_dd.value or "").strip())
        settings_service.set("model_standard", (self.model_standard_dd.value or "").strip())
        settings_service.set("model_quality", (self.model_quality_dd.value or "").strip())
        settings_service.set("briefing_time", (self.briefing_tf.value or "").strip())
        settings_service.set("voice_enabled", "true" if self.voice_sw.value else "false")
        settings_service.set("voice_hotkey", (self.voice_hotkey_tf.value or "").strip())
        settings_service.set("whisper_model", (self.whisper_model_tf.value or "").strip())
        self.page.open(ft.SnackBar(ft.Text(t("settings.saved"))))
        self.on_saved()
