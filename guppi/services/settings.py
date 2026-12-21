"""Key-value settings backed by the settings table, with typed defaults."""

from __future__ import annotations

from guppi.db.engine import session
from guppi.db.models import Setting


DEFAULTS: dict[str, str] = {
    "language": "de",
    # The categories tasks, ideas, goals and notes are filed under, one per
    # line. Empty means the default list of the interface language
    # (services/taxonomy.categories); the first category the user adds stores
    # the whole list.
    "categories": "",
    # The same for appointments, a list of their own (the user, 2026-12-02).
    "appointment_categories": "",
    # Start with the desktop session (see services/autostart.py). On by default:
    # reminders are useless if the app only starts when the user remembers to
    # click it.
    "autostart": "1",
    # colibri's `coli serve` (llm/colibri.py), the local engine since Ollama
    # was removed (journal E101).
    "colibri_base_url": "http://127.0.0.1:8000/v1",
    # The models, as colibri names them ("colibri/<id>"). Empty means the one
    # the colibri server has loaded — a server holds one model, so that is the
    # usual case; the router and the quality model fall back to the standard
    # one in the same way.
    "model_router": "",
    "model_standard": "",
    "model_quality": "",
    # The speech-recognition model for voice input and meeting transcripts — a
    # local faster-whisper model, not a language model. Must match
    # voice.DEFAULT_WHISPER_MODEL, so an untouched install and the default the
    # settings show are the same model.
    "whisper_model": "large-v3-turbo",
    # Where whisper runs (services/whisper_npu.py): "auto" = the NPU when this
    # machine has one and `make npu` fetched the model, else the CPU; "cpu" =
    # always the CPU, the only place the vocabulary hints of E58 work.
    "whisper_device": "auto",
    # Recording devices, by name (see services/voice.py). Empty microphone =
    # the system default; empty system sound = a meeting records the microphone
    # only, which is what a machine without a loopback source can do.
    "audio_input_device": "",
    "system_audio_device": "",
    # Minutes before an entry is due at which it is announced; several are
    # allowed, see services/reminders.py.
    "reminder_leads": "15, 0",
    # Which screen a photo of the shared screen is taken from, by connector
    # name ("HDMI-1") because that is what the layout calls it. Empty means
    # every screen as one picture — which is what the portal gives, and usually
    # more than the meeting is about (see services/screens.py).
    "screen_monitor": "",
    # Whether the desktop is left alone while a picture is taken: no shutter
    # sound (it would land in the recording) and no white flash over all screens
    # (everyone on the call sees it). On by default — a picture is not supposed
    # to be an event. "0" lets both happen.
    "screen_silent": "1",
    # Seconds between two automatic checks of the screen during a meeting
    # recording — a picture is kept only when the screen actually changed.
    # "0" (or anything below screens.MIN_AUTO_SECONDS) turns it off.
    "screen_auto": "60",
    # The calendar subscriptions (services/ics_sync.py): a JSON list of
    # {"id", "url", "category"}, the url an .ics address or a path to an
    # exported file. Empty means none — nothing is fetched then.
    "ics_subscriptions": "",
    # The German state whose public and school holidays the calendar shows
    # (services/holidays.py, services/school_holidays.py), as "DE-BY". Empty
    # means off — no layer and nothing fetched.
    "holiday_state": "",
    # When the last pull ran, ISO. Also written when a pull failed, so a broken
    # feed is retried every fifteen minutes instead of every minute.
    "ics_last_sync": "",
    # Assigned Jira issues and Confluence inline tasks (services/atlassian_sync.py):
    # the site ("https://example.atlassian.net"), the account's e-mail and an
    # API token. Inert until all three are filled in; read only, never written to.
    "atlassian_url": "",
    "atlassian_email": "",
    "atlassian_token": "",
    # Minutes between two pulls; anything below five is raised to five.
    "atlassian_sync_minutes": "15",
    # When the last pull ran (ISO, also after a failure) and what went wrong.
    "atlassian_last_sync": "",
    "atlassian_last_error": "",
    # The automatic export (services/transfer.py): a folder to write a dated
    # copy of the database into, once a day from this time on, keeping this many
    # files. Empty folder means off — nothing is written anywhere.
    "export_dir": "",
    "export_time": "20:00",
    "export_keep": "30",
    # When the last attempt ran (ISO, successful or not) and what went wrong —
    # shown in the settings, so a folder on an unmounted share is visible.
    "export_last": "",
    "export_last_error": "",
    # The one way out of the machine (llm/openrouter.py). Three locks, all shut
    # by default: a switch, a key, and a length threshold. With all three open,
    # an input longer than the threshold is answered by a remote model instead
    # of the local one — for the very long entries the 4B model crawls on.
    "openrouter_enabled": "0",
    "openrouter_api_key": "",
    # A provider model id ("qwen/qwen3-32b"), not a local name. Empty means
    # "not configured", so the switch cannot be on without a model to ask.
    "openrouter_model": "",
    "openrouter_min_chars": "20000",
    # Optional model for the RESEARCH chat mode. Empty keeps the local standard
    # model; a provider id sends only the query/answer generation to OpenRouter.
    # The web search itself still runs locally.
    "research_model": "",
    # Whether the app researches on its own: a capture that asks for facts the
    # organizer cannot know (prices, versions, laws) gets the answer written
    # into its notes. On by default — the check is cheap, and the model only
    # goes to the web when the message really needs it.
    "auto_research": "1",
    # Encrypted chat sync through one shared mailbox (services/mail_sync.py).
    # Off by default and inert until address, password, both servers and the
    # shared secret are filled in.
    "mail_sync_enabled": "0",
    "mail_sync_address": "",
    "mail_sync_password": "",
    "mail_sync_smtp_host": "",
    "mail_sync_smtp_port": "587",
    "mail_sync_smtp_security": "STARTTLS",
    "mail_sync_imap_host": "",
    "mail_sync_imap_port": "993",
    "mail_sync_imap_security": "SSL",
    "mail_sync_secret": "",
    # How many entries gather before they travel in one mail. The sync
    # routine may send fewer — the mail waits for the threshold, not forever.
    "mail_sync_batch_size": "10",
    # A random seed, mixed with this machine's identity — see mail_sync.instance_id.
    "mail_sync_instance_seed": "",
    # ISO timestamps of the last scan / attempt, and the last error shown in
    # the settings. The scan window is only advanced after a clean read.
    "mail_sync_last_scan": "",
    "mail_sync_last_sync": "",
    # Last successful transfer in either direction — what the settings card
    # shows. Kept apart from last_sync, which gates the periodic pull: a push
    # after a capture must not postpone the next scan by fifteen minutes.
    "mail_sync_last_activity": "",
    "mail_sync_last_error": "",
    # Starts at 0: the first sync hashes the existing backlog without sending it.
    "mail_sync_items_initialized": "0",
    # Applied item-event ids, one per line — a duplicate mail must not apply twice.
    "mail_sync_seen_events": "",
}


# On the phone the cloud is the only model (E169): the switch starts open and every input may go — the key and the
# model, the other two locks, stay the user's to set.
PHONE_DEFAULTS: dict[str, str] = {"openrouter_enabled": "1", "openrouter_min_chars": "0"}


def _defaults() -> dict[str, str]:
    from guppi import device

    return {**DEFAULTS, **PHONE_DEFAULTS} if device.on_android() else DEFAULTS


def get(key: str) -> str | None:
    with session() as s:
        row = s.get(Setting, key)
        if row is not None and row.value is not None:
            return row.value
    return _defaults().get(key)


def set(key: str, value: str | None) -> None:
    with session() as s:
        row = s.get(Setting, key)
        if row is None:
            s.add(Setting(key=key, value=value))
        else:
            row.value = value


def all_with_defaults() -> dict[str, str | None]:
    values: dict[str, str | None] = dict(_defaults())
    with session() as s:
        for row in s.query(Setting).all():
            values[row.key] = row.value
    return values
