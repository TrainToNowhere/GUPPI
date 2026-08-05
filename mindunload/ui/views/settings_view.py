"""Settings, built to `mockup/`: three labelled groups, each one card.

Interface (language, briefing time, how a notification announces itself), AI
models (one field per role, each with the line that says what that role is
for), and Data (where the database lives, plus export/import).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable

import flet as ft

from mindunload import paths
from mindunload.i18n import t
from mindunload.services import announce
from mindunload.services import ollama_check
from mindunload.services import reminders
from mindunload.services import settings as settings_service
from mindunload.services import transfer
from mindunload.services import voice
from mindunload.ui import theme

log = logging.getLogger(__name__)

# One column width for the whole form. Dropdowns ignore a Column's cross-axis
# stretch in flet 0.28 and shrink to their longest option, so they are given
# the width explicitly; text fields fill on their own.
CARD_WIDTH = 720
FIELD_WIDTH = CARD_WIDTH - 2 * theme.SPACE_6


class SettingsView:
    def __init__(self, page: ft.Page, on_saved: Callable[[], None]):
        self.page = page
        self.on_saved = on_saved
        self.subtitle = t("settings.subtitle")
        # Pickers live in the page overlay and must be registered exactly once,
        # unlike the form itself, which is rebuilt on every refresh().
        self.export_picker = ft.FilePicker(on_result=self._export_result)
        self.import_picker = ft.FilePicker(on_result=self._import_result)
        page.overlay.extend([self.export_picker, self.import_picker])
        self.body = ft.Column(
            [], spacing=0, scroll=ft.ScrollMode.AUTO, expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )
        self.control = ft.Container(
            self.body,
            padding=ft.padding.only(theme.SPACE_8, 0, theme.SPACE_8, theme.SPACE_8),
            expand=True,
        )
        self._build()

    def refresh(self) -> None:
        # Rebuild so a model pulled while the app runs shows up in the lists.
        self._build()
        if self.body.page is not None:
            self.body.update()

    # --- fields -----------------------------------------------------------

    def _model_field(
        self, key: str, hint: str, installed: list[str], current: str,
        empty_option: str | None = None,
    ) -> list[ft.Control]:
        """A model role: its field, then the line saying what the role does."""
        options = [ft.dropdown.Option("", empty_option)] if empty_option else []
        names = list(installed)
        if current and current not in names:
            # Never silently drop a configured model just because it is not pulled.
            names.append(current)
        options += [ft.dropdown.Option(name) for name in names]
        field = theme.dropdown(
            label=t(f"settings.{key}"), value=current, options=options, width=FIELD_WIDTH
        )
        setattr(self, f"{key}_dd", field)
        return [field, theme.muted(hint, size=theme.SIZE_META)]

    def _device_field(self, key: str, current: str, devices: list[str]) -> ft.Control:
        """A recording device, chosen by name, with an empty option meaning
        "system default" for the mic and "off" for the system sound."""
        names = list(devices)
        if current and current not in names:
            # A device that is unplugged right now must not be dropped from the
            # setting just because this form was opened without it.
            names.append(current)
        return theme.dropdown(
            label=t(f"settings.{key}"),
            value=current,
            width=FIELD_WIDTH,
            options=[ft.dropdown.Option("", t(f"settings.{key}.empty"))]
            + [ft.dropdown.Option(name) for name in names],
        )

    def _audio_hint(self, devices: list[str]) -> str:
        """What to pick for the system sound. The monitor input is named
        differently on every machine, so the guess is offered as a suggestion
        rather than switched on: recording what the speakers play is a decision
        the user makes, not one a heuristic makes for them."""
        if not devices:
            return t("settings.audio.none")
        hint = t("settings.system_audio_device.hint")
        guess = voice.guess_system_audio_device(devices)
        if guess and not (self.system_audio_dd.value or "").strip():
            suggestion = t("settings.system_audio_device.guess", device=guess)
            return f"{hint} {suggestion}"
        return hint

    def _group(self, label: str, body: list[ft.Control]) -> list[ft.Control]:
        return [
            theme.section_title(label),
            ft.Container(
                theme.card(
                    ft.Column(body, spacing=theme.SPACE_3, tight=True), padding=theme.SPACE_6
                ),
                width=CARD_WIDTH,
            ),
        ]

    def _build(self) -> None:
        values = settings_service.all_with_defaults()
        installed = ollama_check.list_models(
            values.get("ollama_base_url") or "http://localhost:11434"
        )

        self.language_dd = theme.dropdown(
            label=t("settings.language"),
            width=FIELD_WIDTH,
            value=values.get("language") or "de",
            options=[
                ft.dropdown.Option("de", t("settings.language.de")),
                ft.dropdown.Option("en", t("settings.language.en")),
            ],
        )
        self.briefing_tf = theme.text_field(
            label=t("settings.briefing_time"),
            value=values.get("briefing_time") or "",
            width=200,
        )
        self.leads_tf = theme.text_field(
            label=t("settings.reminder_leads"),
            value=values.get("reminder_leads") or "",
            width=200,
        )
        self.ollama_url_tf = theme.text_field(
            label=t("settings.ollama_base_url"),
            value=values.get("ollama_base_url") or "",
            width=FIELD_WIDTH,
        )

        # Recording devices, by name: an index would point at a different
        # device as soon as a headset is plugged in (see services/voice.py).
        input_devices = voice.list_input_devices()
        self.audio_input_dd = self._device_field(
            "audio_input_device", values.get("audio_input_device") or "", input_devices
        )
        self.system_audio_dd = self._device_field(
            "system_audio_device",
            values.get("system_audio_device") or "",
            input_devices,
        )

        # The two announcement switches share one stored value, so the pair can
        # never both be on — see services/announce.py.
        self.sound_mode = announce.mode()
        self.speech_sw = ft.Switch(
            label=t("settings.sound.speech"),
            value=self.sound_mode == announce.SPEECH,
            active_color=theme.ACCENT,
            on_change=lambda e: self._set_sound(announce.SPEECH, e.control.value),
        )
        self.chime_sw = ft.Switch(
            label=t("settings.sound.chime"),
            value=self.sound_mode == announce.CHIME,
            active_color=theme.ACCENT,
            on_change=lambda e: self._set_sound(announce.CHIME, e.control.value),
        )

        interface = [
            self.language_dd,
            theme.muted(t("settings.language.restart"), size=theme.SIZE_META),
            ft.Row(
                [self.briefing_tf, theme.muted(t("settings.briefing.hint"), size=theme.SIZE_META)],
                spacing=theme.SPACE_4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            ft.Row(
                [
                    self.leads_tf,
                    theme.muted(t("settings.reminder_leads.hint"), size=theme.SIZE_META, expand=True),
                ],
                spacing=theme.SPACE_4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            self.speech_sw,
            self.chime_sw,
            theme.muted(t("settings.sound.hint"), size=theme.SIZE_META),
            self.audio_input_dd,
            self.system_audio_dd,
            theme.muted(self._audio_hint(input_devices), size=theme.SIZE_META),
        ]

        models: list[ft.Control] = [
            self.ollama_url_tf,
            theme.muted(
                t("settings.models.hint") if installed else t("settings.models.unreachable"),
                size=theme.SIZE_META,
            ),
        ]
        models += self._model_field(
            "model_router", t("settings.model_router.hint"), installed,
            values.get("model_router") or "", empty_option=t("settings.model_router.empty"),
        )
        models += self._model_field(
            "model_standard", t("settings.model_standard.hint"), installed,
            values.get("model_standard") or "",
        )
        models += self._model_field(
            "model_quality", t("settings.model_quality.hint"), installed,
            values.get("model_quality") or "",
        )

        data = [
            theme.muted(t("settings.data.hint", path=str(paths.db_path())), size=theme.SIZE_SMALL),
            ft.Row(
                [
                    theme.primary_button(
                        t("settings.export"), icon=ft.Icons.UPLOAD_FILE, on_click=self._pick_export
                    ),
                    theme.secondary_button(
                        t("settings.import"), icon=ft.Icons.DOWNLOAD, on_click=self._pick_import
                    ),
                ],
                spacing=theme.SPACE_2,
            ),
            theme.muted(t("settings.transfer.hint"), size=theme.SIZE_META),
        ]

        self.body.controls = (
            self._group(t("settings.group.ui"), interface)
            + self._group(t("settings.group.models"), models)
            + self._group(t("settings.group.data"), data)
            + [
                ft.Container(
                    ft.Row([theme.primary_button(t("action.save"), on_click=self._save)]),
                    padding=ft.padding.only(top=theme.SPACE_6),
                )
            ]
        )

    # --- notification sound -----------------------------------------------

    def _set_sound(self, channel: str, enabled: bool) -> None:
        """One switch on means the other goes off; the pair is one setting."""
        if enabled:
            self.sound_mode = channel
        elif self.sound_mode == channel:
            self.sound_mode = announce.OFF
        self.speech_sw.value = self.sound_mode == announce.SPEECH
        self.chime_sw.value = self.sound_mode == announce.CHIME
        if self.speech_sw.page is not None:
            self.speech_sw.update()
            self.chime_sw.update()
        # Switching one on plays it once: whether the machine can actually
        # speak or beep is something you want to hear here, not at 08:30.
        if enabled:
            announce.preview(channel)

    # --- export / import --------------------------------------------------

    def _pick_export(self, e: ft.ControlEvent) -> None:
        self.export_picker.save_file(
            dialog_title=t("settings.export"),
            file_name=f"mindunload-{datetime.now():%Y-%m-%d}.json",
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
        settings_service.set("audio_input_device", (self.audio_input_dd.value or "").strip())
        settings_service.set("system_audio_device", (self.system_audio_dd.value or "").strip())
        # Stored normalized, so the field shows what the reminders actually do
        # rather than what was typed ("15,60,x" comes back as "60, 15").
        leads = reminders.parse_leads(self.leads_tf.value)
        settings_service.set("reminder_leads", reminders.format_leads(leads))
        self.leads_tf.value = reminders.format_leads(leads)
        announce.set_mode(self.sound_mode)
        self.page.open(ft.SnackBar(ft.Text(t("settings.saved"))))
        self.on_saved()
