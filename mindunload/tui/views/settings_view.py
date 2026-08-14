"""Settings: language, Ollama URL, models, briefing time, sound, export/import.

The GUI opens a native FilePicker for transfer; here the path is typed. It is
prefilled with the same default name the GUI proposes, and ~ is expanded.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Input, Label, Select, Static, Switch

from mindunload.i18n import t
from mindunload.services import announce
from mindunload.services import ollama_check
from mindunload.services import reminders
from mindunload.services import settings as settings_service
from mindunload.services import transfer
from mindunload.services import voice

log = logging.getLogger(__name__)

NO_MODEL = "—"  # router may be empty ("use the standard model")


class SettingsView(VerticalScroll):
    BINDINGS = [
        ("ctrl+s", "save", t("action.save")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self, on_saved) -> None:
        super().__init__(id="settings-view")
        self.on_saved = on_saved

    def compose(self) -> ComposeResult:
        yield from self._widgets()

    def _widgets(self):
        """Built without `with` blocks so refresh_view() can rebuild the form
        outside of a compose context."""
        values = settings_service.all_with_defaults()
        installed = ollama_check.list_models(values.get("ollama_base_url") or "http://localhost:11434")

        yield Label(t("settings.language"))
        yield Select(
            [(t("settings.language.de"), "de"), (t("settings.language.en"), "en")],
            value=values.get("language") or "de",
            allow_blank=False,
            id="language",
        )
        yield Static(t("settings.language.restart"), classes="hint")

        yield Label(t("settings.ollama_base_url"))
        yield Input(value=values.get("ollama_base_url") or "", id="ollama_base_url")
        yield Static(t("settings.models.hint") if installed else t("settings.models.unreachable"), classes="hint")

        for key, allow_empty in (("model_router", True), ("model_standard", False), ("model_quality", False)):
            options, value = self._model_options(installed, values.get(key) or "", allow_empty)
            yield Label(t(f"settings.{key}"))
            yield Select(options, value=value, allow_blank=False, id=key)

        yield Label(t("settings.briefing_time"))
        yield Input(value=values.get("briefing_time") or "", id="briefing_time")

        yield Label(t("settings.reminder_leads"))
        yield Input(value=values.get("reminder_leads") or "", id="reminder_leads")
        yield Static(t("settings.reminder_leads.hint"), classes="hint")

        # Recording devices, by name: an index points at a different device as
        # soon as a headset is plugged in (see services/voice.py). The empty
        # option means the system default for the mic, and "microphone only"
        # for the system sound — recording what the speakers play is chosen.
        input_devices = voice.list_input_devices()
        for key in ("audio_input_device", "system_audio_device"):
            options, value = self._device_options(input_devices, values.get(key) or "", key)
            yield Label(t(f"settings.{key}"))
            yield Select(options, value=value, allow_blank=False, id=key)
        yield Static(self._audio_hint(input_devices, values), classes="hint")

        # Speech and chime share one stored value: switching one on switches
        # the other off (see services/announce.py).
        mode = announce.mode()
        yield Label(t("settings.sound.speech"))
        yield Switch(value=mode == announce.SPEECH, id="sound-speech")
        yield Label(t("settings.sound.chime"))
        yield Switch(value=mode == announce.CHIME, id="sound-chime")
        yield Static(t("settings.sound.hint"), classes="hint")

        yield Button(t("action.save"), variant="primary", id="save-settings")

        yield Static(t("settings.transfer"), classes="section")
        yield Static(t("settings.transfer.hint"), classes="hint")
        yield Input(
            value=str(Path.home() / f"mindunload-{datetime.now():%Y-%m-%d}.json"),
            placeholder=t("settings.transfer.path"),
            id="transfer-path",
        )
        yield Horizontal(
            Button(t("settings.export"), id="export", compact=True),
            Button(t("settings.import"), id="import", compact=True),
            classes="bubble-actions",
        )

    def _model_options(self, installed: list[str], current: str, allow_empty: bool = False):
        """Pick from the installed models; a configured but missing one stays selectable."""
        names = list(installed)
        if current and current not in names:
            names.append(current)  # never silently drop a configured model
        options = [(t("settings.model_router.empty"), NO_MODEL)] if allow_empty else []
        options += [(name, name) for name in names]
        if not options:
            options = [(NO_MODEL, NO_MODEL)]
        value = current or NO_MODEL
        if value not in {v for _, v in options}:
            options.append((value, value))
        return options, value

    def _device_options(self, devices: list[str], current: str, key: str):
        """Pick from the machine's recording devices; a device that is unplugged
        right now stays selectable rather than falling out of the setting."""
        names = list(devices)
        if current and current not in names:
            names.append(current)
        options = [(t(f"settings.{key}.empty"), NO_MODEL)] + [(name, name) for name in names]
        return options, current or NO_MODEL

    def _audio_hint(self, devices: list[str], values: dict) -> str:
        """What to pick for the system sound — the monitor input is named
        differently on every machine, so its name is offered as a suggestion
        rather than switched on behind the user's back."""
        if not devices:
            return t("settings.audio.none")
        hint = t("settings.system_audio_device.hint")
        guess = voice.guess_system_audio_device(devices)
        if guess and not (values.get("system_audio_device") or "").strip():
            return f"{hint} {t('settings.system_audio_device.guess', device=guess)}"
        return hint

    def focus_list(self) -> None:
        self.query_one("#language", Select).focus()

    async def refresh_view(self) -> None:
        """Rebuild so a model pulled while the app runs shows up in the lists."""
        await self.remove_children()
        await self.mount_all(list(self._widgets()))

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    # --- actions -----------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save-settings":
            self.action_save()
        elif event.button.id == "export":
            self._export()
        elif event.button.id == "import":
            self._import()

    def on_switch_changed(self, event: Switch.Changed) -> None:
        """Only one of the two announcement channels may be on."""
        pairs = {"sound-speech": "sound-chime", "sound-chime": "sound-speech"}
        other_id = pairs.get(event.switch.id or "")
        if other_id is None or not event.value:
            return
        other = self.query_one(f"#{other_id}", Switch)
        if other.value:
            # Programmatic, so it must not bounce back into this handler.
            with other.prevent(Switch.Changed):
                other.value = False
        announce.preview(announce.SPEECH if event.switch.id == "sound-speech" else announce.CHIME)

    def _sound_mode(self) -> str:
        if self.query_one("#sound-speech", Switch).value:
            return announce.SPEECH
        if self.query_one("#sound-chime", Switch).value:
            return announce.CHIME
        return announce.OFF

    def _value(self, widget_id: str) -> str:
        widget = self.query_one(f"#{widget_id}")
        raw = widget.value if isinstance(widget, Input) else str(widget.value)
        return "" if raw == NO_MODEL else raw.strip()

    def action_save(self) -> None:
        for key in (
            "language", "ollama_base_url", "model_router", "model_standard", "model_quality",
            "briefing_time", "audio_input_device", "system_audio_device",
        ):
            settings_service.set(key, self._value(key))
        # Stored normalized, so the field shows what the reminders actually do
        # rather than what was typed ("15,60,x" comes back as "60, 15").
        settings_service.set(
            "reminder_leads", reminders.format_leads(reminders.parse_leads(self._value("reminder_leads")))
        )
        announce.set_mode(self._sound_mode())
        self.notify(t("settings.saved"))
        self.on_saved()

    def _path(self) -> Path:
        return Path(self.query_one("#transfer-path", Input).value.strip()).expanduser()

    def _export(self) -> None:
        path = self._path()
        try:
            count = transfer.export_to_file(path)
        except OSError as error:
            log.exception("export failed")
            self.notify(t("settings.transfer.failed", error=error), severity="error")
            return
        self.notify(t("settings.export.done", n=count, path=path))

    def _import(self) -> None:
        path = self._path()
        try:
            report = transfer.import_from_file(path)
        except (OSError, ValueError) as error:
            log.exception("import failed")
            self.notify(t("settings.transfer.failed", error=error), severity="error")
            return
        self.notify(
            t(
                "settings.import.done",
                n=report.items,
                links=report.links,
                shopping=report.skipped_shopping,
                invalid=report.skipped_invalid,
            )
        )
        self.on_saved()
