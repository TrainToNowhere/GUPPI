"""Settings described as data, so the Vue form can render every group.

The frontend gets label, kind, current value, options and the one-line hint
from here. Saving is the same key/value write either way — this module only
decides what a control looks like.
"""

from __future__ import annotations

from guppi import device, paths
from guppi.i18n import t
from guppi.llm import colibri
from guppi.llm import openrouter
from guppi.services import announce
from guppi.services import atlassian_sync
from guppi.services import autostart
from guppi.services import holidays
from guppi.services import ics_sync
from guppi.services import mail_sync
from guppi.services import screens
from guppi.services import settings as settings_service
from guppi.services import taxonomy
from guppi.services import transfer
from guppi.services import voice
from guppi.services import whisper_npu


SECRET_KEYS = frozenset({"openrouter_api_key", "atlassian_token", "mail_sync_password", "mail_sync_secret"})


def _option(value: str, label: str, group: str | None = None) -> dict:
    entry = {"value": value, "label": label}
    if group:
        entry["group"] = group
    return entry


def _field(key: str, kind: str, label: str, value, hint: str = "", **extra) -> dict:
    entry = {
        "key": key,
        "kind": kind,
        "label": label,
        "value": value,
        "hint": hint,
    }
    if kind == "password":
        # A secret never leaves the backend; the form only learns whether one is stored.
        entry["value"] = ""
        entry["is_set"] = bool(value)
    entry.update(extra)
    return entry


def _switch(key: str, label: str, on: bool, hint: str = "", **extra) -> dict:
    return _field(key, "switch", label, "1" if on else "0", hint, **extra)


def cloud_model_options(current: str = "", empty_label: str | None = None) -> list[dict]:
    """The five-newest-per-provider list the settings UI shows."""
    models = openrouter.newest_models()
    known = {model.id for model in models}
    options = [_option("", empty_label or t("settings.cloud.model.choose"))]
    if current and current not in known:
        options.append(
            _option(current, t("settings.cloud.model.current", model=current))
        )
    for model in models:
        if model.prompt_cost is None and model.completion_cost is None:
            cost = t("settings.cloud.model.cost.unknown")
        else:
            cost = t(
                "settings.cloud.model.cost",
                input=openrouter.format_cost(model.prompt_cost),
                output=openrouter.format_cost(model.completion_cost),
            )
        options.append(
            _option(
                model.id,
                t(
                    "settings.cloud.model.option",
                    model=model.short_name,
                    cost=cost,
                ),
                group=model.provider,
            )
        )
    return options


# Settings a phone has no use for (E169): the login entry, the speaker and microphones of a desktop, screen capture,
# colibri and its speech models, and an export folder (a folder picker of the desktop). Whole sections each, so the
# section titles of what stays still stand on their first field — except the cloud's length threshold: on the phone
# every input goes to the cloud (settings.PHONE_DEFAULTS), there is no local model to keep short ones.
DESKTOP_ONLY = frozenset({
    "autostart", "notify_sound", "audio_input_device", "system_audio_device", "screen_monitor", "screen_auto",
    "screen_silent", "colibri_base_url", "whisper_model", "whisper_device", "export_dir", "export_time", "export_keep",
    "openrouter_min_chars",
})


def build() -> dict:
    """Everything the settings page needs: groups, controls, values, statuses."""
    values = settings_service.all_with_defaults()
    phone = device.on_android()
    colibri_names = [] if phone else colibri.list_models()
    input_devices = [] if phone else voice.list_input_devices()
    monitor_names = [] if phone else [monitor.name for monitor in screens.monitors()]

    language = _field(
        "language",
        "select",
        t("settings.language"),
        values.get("language") or "de",
        t("settings.language.restart"),
        section=t("settings.section.general"),
        options=[
            _option("de", t("settings.language.de")),
            _option("en", t("settings.language.en")),
        ],
    )
    sound_mode = announce.mode()
    sound = _field(
        "notify_sound",
        "select",
        t("settings.sound.mode"),
        sound_mode,
        t("settings.sound.hint"),
        options=[
            _option(announce.OFF, t("settings.sound.off")),
            _option(announce.SPEECH, t("settings.sound.speech")),
            _option(announce.CHIME, t("settings.sound.chime")),
        ],
    )

    interface = [
        language,
        _switch(
            "autostart",
            t("settings.autostart"),
            (values.get("autostart") or autostart.DEFAULT) != "0",
            t("settings.autostart.hint")
            if autostart.is_supported()
            else t("settings.autostart.unsupported"),
            disabled=not autostart.is_supported(),
        ),
        _field(
            "reminder_leads",
            "text",
            t("settings.reminder_leads"),
            values.get("reminder_leads") or "",
            t("settings.reminder_leads.hint"),
            section=t("settings.section.reminders"),
        ),
        sound,
        _field(
            "audio_input_device",
            "select",
            t("settings.audio_input_device"),
            values.get("audio_input_device") or "",
            t("settings.audio.none") if not input_devices else t("settings.audio_input_device.hint"),
            section=t("settings.section.audio"),
            options=[_option("", t("settings.audio_input_device.empty"))]
            + [_option(name, name) for name in input_devices],
        ),
        _field(
            "system_audio_device",
            "select",
            t("settings.system_audio_device"),
            values.get("system_audio_device") or "",
            t("settings.system_audio_device.hint"),
            options=[_option("", t("settings.system_audio_device.empty"))]
            + [_option(name, name) for name in input_devices],
        ),
        _field(
            "screen_monitor",
            "select",
            t("settings.screen_monitor"),
            values.get("screen_monitor") or "",
            "",
            options=[_option("", t("settings.screen_monitor.all"))]
            + [_option(name, name) for name in monitor_names],
        ),
        _field(
            "screen_auto",
            "text",
            t("settings.screen_auto"),
            values.get("screen_auto") or "",
            t("settings.screen_auto.hint"),
        ),
        _switch(
            "screen_silent",
            t("settings.screen_silent"),
            (values.get("screen_silent") or "1") != "0",
            t("settings.screen_silent.hint"),
        ),
    ]

    models = [
        _field(
            "colibri_base_url",
            "text",
            t("settings.colibri_base_url"),
            values.get("colibri_base_url") or "",
            t("settings.colibri.hint", models=", ".join(colibri_names))
            if colibri_names
            else t("settings.colibri.unreachable"),
            section=t("settings.section.local_models"),
        ),
        _field(
            "whisper_model",
            "select",
            t("settings.whisper_model"),
            values.get("whisper_model") or "",
            t("settings.whisper_model.hint"),
            section=t("settings.section.speech"),
            options=[_option(name, name) for name in voice.WHISPER_MODELS],
        ),
        _field(
            "whisper_device",
            "select",
            t("settings.whisper_device"),
            values.get("whisper_device") or "auto",
            t(f"settings.whisper_device.{whisper_npu.status(values.get('whisper_model') or voice.DEFAULT_WHISPER_MODEL)}"),
            options=[
                _option("auto", t("settings.whisper_device.auto")),
                _option("cpu", t("settings.whisper_device.cpu")),
            ],
        ),
    ]

    cloud_models = cloud_model_options(values.get("openrouter_model") or "")
    cloud = [
        _switch(
            "openrouter_enabled",
            t("settings.cloud.enabled"),
            (values.get("openrouter_enabled") or "0") == "1",
            t("settings.cloud.enabled.hint"),
            section=t("settings.section.cloud"),
        ),
        _field(
            "openrouter_api_key",
            "password",
            t("settings.cloud.key"),
            values.get("openrouter_api_key") or "",
            t("settings.cloud.key.hint"),
            placeholder=t("settings.cloud.key.empty"),
        ),
        _field(
            "openrouter_model",
            "select",
            t("settings.cloud.model"),
            values.get("openrouter_model") or "",
            t("settings.cloud.model.hint"),
            options=cloud_models,
            reloadable=True,
        ),
        _field(
            "openrouter_min_chars",
            "select",
            t("settings.cloud.min_chars"),
            str(values.get("openrouter_min_chars") or ""),
            t("settings.cloud.min_chars.hint"),
            options=[
                _option(str(choice), str(choice))
                for choice in (10000, 20000, 50000, 100000)
            ],
        ),
    ]

    research = [
        _field(
            "research_model",
            "select",
            t("settings.research_model"),
            values.get("research_model") or "",
            t("settings.research_model.hint"),
            section=t("settings.section.research"),
            reloadable=True,
            options=cloud_model_options(
                values.get("research_model") or "",
                empty_label=t("settings.research.local"),
            ),
        ),
        _switch(
            "auto_research",
            t("settings.auto_research"),
            (values.get("auto_research") or "1") != "0",
            t("settings.auto_research.hint"),
        ),
    ]

    data = [
        _field(
            "export_dir",
            "text",
            t("settings.export_dir"),
            values.get("export_dir") or "",
            t("settings.export_dir.hint"),
            section=t("settings.section.backup"),
            placeholder=t("settings.export_dir.empty"),
        ),
        _field(
            "export_time",
            "text",
            t("settings.export_time"),
            values.get("export_time") or transfer.AUTO_TIME,
            "",
        ),
        _field(
            "export_keep",
            "text",
            t("settings.export_keep"),
            values.get("export_keep") or str(transfer.AUTO_KEEP),
            t("settings.export_keep.hint"),
        ),
    ]

    if phone:
        # No folder to back up into on a phone: export and import only, to move entries between devices (E171).
        data = [_field("transfer", "actions", t("settings.transfer"), "", section=t("settings.section.transfer"))]

    calendar = [
        _field(
            "ics_url",
            "text",
            t("settings.ics_url"),
            values.get("ics_url") or "",
            t("settings.ics_url.hint"),
            section=t("settings.section.calendar"),
        ),
        _field(
            "ics_category",
            "select",
            t("settings.ics_category"),
            values.get("ics_category") or "",
            t("settings.ics_category.hint"),
            options=[_option("", t("settings.ics_category.none"))]
                    + [_option(name, name) for name in taxonomy.categories(taxonomy.APPOINTMENT)],
        ),
        *(
            _field(
                taxonomy.COLOR_KEY_PREFIX + taxonomy.slug(name),
                "select",
                t("settings.appointment_color", category=name),
                values.get(taxonomy.COLOR_KEY_PREFIX + taxonomy.slug(name)) or "",
                t("settings.appointment_color.hint") if index == 0 else "",
                options=[_option("", t("settings.appointment_color.none"))]
                        + [_option(key, t(f"color.{key}")) for key in taxonomy.APPOINTMENT_PALETTE],
                swatch=True,
            )
            for index, name in enumerate(taxonomy.categories(taxonomy.APPOINTMENT))
        ),
        _field(
            "holiday_state",
            "select",
            t("settings.holiday_state"),
            values.get("holiday_state") or "",
            t("settings.holiday_state.hint"),
            options=[_option("", t("settings.holiday_state.off"))]
                    + [_option(code, name) for code, name in holidays.STATES.items()],
        ),
    ]

    atlassian = [
        _field(
            "atlassian_url",
            "text",
            t("settings.atlassian_url"),
            values.get("atlassian_url") or "",
            t("settings.atlassian_url.hint"),
            section=t("settings.section.atlassian"),
            placeholder="https://example.atlassian.net",
        ),
        _field(
            "atlassian_email",
            "text",
            t("settings.atlassian_email"),
            values.get("atlassian_email") or "",
            "",
        ),
        _field(
            "atlassian_token",
            "password",
            t("settings.atlassian_token"),
            values.get("atlassian_token") or "",
            t("settings.atlassian_token.hint"),
        ),
        _field(
            "atlassian_sync_minutes",
            "text",
            t("settings.atlassian_sync_minutes"),
            values.get("atlassian_sync_minutes") or str(atlassian_sync.DEFAULT_MINUTES),
            t("settings.atlassian_sync_minutes.hint", min=atlassian_sync.MIN_MINUTES),
        ),
    ]

    mail = [
        _switch(
            "mail_sync_enabled",
            t("settings.mail.enabled"),
            (values.get("mail_sync_enabled") or "0") == "1",
            t("settings.mail.enabled.hint"),
            section=t("settings.section.mail_account"),
        ),
        _field(
            "mail_sync_batch_size",
            "text",
            t("settings.mail.batch_size"),
            values.get("mail_sync_batch_size") or str(mail_sync.DEFAULT_BATCH_SIZE),
            t("settings.mail.batch_size.hint"),
            section=t("settings.section.mail_account"),
        ),
        _field(
            "mail_sync_address",
            "text",
            t("settings.mail.address"),
            values.get("mail_sync_address") or "",
            t("settings.mail.address.hint"),
        ),
        _field(
            "mail_sync_password",
            "password",
            t("settings.mail.password"),
            values.get("mail_sync_password") or "",
            t("settings.mail.password.hint"),
        ),
        _field(
            "mail_sync_smtp_host",
            "text",
            t("settings.mail.host"),
            values.get("mail_sync_smtp_host") or "",
            "",
            section=t("settings.mail.smtp"),
        ),
        _field(
            "mail_sync_smtp_port",
            "text",
            t("settings.mail.port"),
            values.get("mail_sync_smtp_port") or "587",
            "",
            section=t("settings.mail.smtp"),
        ),
        _field(
            "mail_sync_smtp_security",
            "select",
            t("settings.mail.security"),
            values.get("mail_sync_smtp_security") or mail_sync.STARTTLS,
            t("settings.mail.security.hint"),
            options=[
                _option(security, t(f"settings.mail.security.{security.lower()}"))
                for security in mail_sync.SECURITIES
            ],
        ),
        _field(
            "mail_sync_imap_host",
            "text",
            t("settings.mail.host"),
            values.get("mail_sync_imap_host") or "",
            "",
            section=t("settings.mail.imap"),
        ),
        _field(
            "mail_sync_imap_port",
            "text",
            t("settings.mail.port"),
            values.get("mail_sync_imap_port") or "993",
            "",
            section=t("settings.mail.imap"),
        ),
        _field(
            "mail_sync_imap_security",
            "select",
            t("settings.mail.security"),
            values.get("mail_sync_imap_security") or mail_sync.SSL,
            "",
            options=[
                _option(security, t(f"settings.mail.security.{security.lower()}"))
                for security in mail_sync.SECURITIES
            ],
        ),
        _field(
            "mail_sync_secret",
            "password",
            t("settings.mail.secret"),
            values.get("mail_sync_secret") or "",
            t("settings.mail.secret.hint"),
            section=t("settings.section.mail_secret"),
        ),
    ]

    hidden = DESKTOP_ONLY if phone else frozenset()
    return {
        "values": {key: value for key, value in values.items() if key not in SECRET_KEYS},
        "db_path": str(paths.db_path()),
        "phone": phone,
        "groups": [
            {"key": key, "label": label, "fields": [field for field in fields if field["key"] not in hidden]}
            for key, label, fields in (
                ("general", t("settings.group.general"), interface),
                ("models", t("settings.group.models"), models + cloud + research),
                ("data", t("settings.group.data"), data + calendar + atlassian),
                ("mail", t("settings.group.mail"), mail),
            )
        ],
        "status": {
            "export": _export_status(values),
            "ics": _ics_status(values),
            "atlassian": _atlassian_status(values),
            "cloud": t(f"settings.cloud.state.{openrouter.state()}"),
            "mail": _mail_status(values),
        },
    }


def _export_status(values: dict) -> str:
    if not (values.get("export_dir") or "").strip():
        return t("settings.export.nothing")
    error = (values.get("export_last_error") or "").strip()
    if error:
        return t("settings.export.failed", error=error)
    last = (values.get("export_last") or "").strip()
    if not last:
        return t("settings.export.never")
    return t("settings.export.last", when=last[:16].replace("T", " "), path=values.get("export_dir"))


def _ics_status(values: dict) -> str:
    if not (values.get("ics_url") or "").strip():
        return t("settings.ics.nothing")
    raw = values.get("ics_last_sync") or ""
    if not raw:
        return t("settings.ics.never")
    return t("settings.ics.last", when=raw[:16].replace("T", " "))


def _atlassian_status(values: dict) -> str:
    if not all((values.get(key) or "").strip() for key in ("atlassian_url", "atlassian_email", "atlassian_token")):
        return t("settings.atlassian.nothing")
    if not values["atlassian_url"].strip().lower().startswith("https://"):
        return t("settings.atlassian.insecure")
    error = (values.get("atlassian_last_error") or "").strip()
    if error:
        return t("settings.atlassian.failed", error=error)
    raw = values.get("atlassian_last_sync") or ""
    if not raw:
        return t("settings.atlassian.never")
    return t("settings.atlassian.last", when=raw[:16].replace("T", " "))


def _mail_status(values: dict) -> str:
    if (values.get("mail_sync_enabled") or "0") != "1":
        return t("settings.mail.off")
    required = (
        values.get("mail_sync_address"),
        values.get("mail_sync_password"),
        values.get("mail_sync_smtp_host"),
        values.get("mail_sync_imap_host"),
        values.get("mail_sync_secret"),
    )
    if not all(required):
        return t("settings.mail.incomplete")
    raw = (values.get("mail_sync_last_sync") or "").strip()
    if not raw:
        return t("settings.mail.never")
    return t("settings.mail.last", when=raw[:16].replace("T", " "))


def clear(key: str) -> None:
    """Remove a stored secret — the one thing an empty value in `save` cannot do."""
    if key not in SECRET_KEYS:
        raise ValueError("only a stored secret can be cleared")
    settings_service.set(key, "")


def save(key: str, value: str) -> None:
    """Write one setting, with the few side effects the key owns."""
    if key == "notify_sound":
        announce.set_mode(value)
        return
    if key in SECRET_KEYS and value == "":
        return  # the form never holds the secret: empty means "unchanged"
    if key == "atlassian_url" and value.strip() and not value.strip().lower().startswith("https://"):
        raise ValueError("the Atlassian site must be an https:// address")
    if key == "ics_category" and value and taxonomy.resolve_category(value, taxonomy.APPOINTMENT) is None:
        raise ValueError("not an appointment category")
    if key.startswith(taxonomy.COLOR_KEY_PREFIX):
        taxonomy.check_appointment_color(key, value)
    if key == "holiday_state" and value and value not in holidays.STATES:
        raise ValueError("unknown state")
    settings_service.set(key, value)
    if key == "language":
        from guppi import i18n

        i18n.set_language(value or "de")
    elif key == "autostart":
        autostart.ensure()
