"""The device GUPPI runs on: the desktop, or an Android phone inside the app in `android/` (E168–E169).

On the phone the backend runs in-process under Chaquopy. There is no colibri and no speaker of its own: every model
call goes to the cloud (OpenRouter, llm/cloud_media.py for speech, pictures and embeddings), and a reminder is an Android notification posted by the app's Java side
(`com.guppi.app.Bridge`).
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)


def on_android() -> bool:
    return sys.platform == "android"


def notify(title: str, body: str) -> bool:
    """Post a phone notification; False off the phone or when the bridge fails."""
    if not on_android():
        return False
    try:
        from java import jclass  # Chaquopy's bridge to the app's Java classes

        jclass("com.guppi.app.Bridge").notify(title, body)
        return True
    except Exception:  # noqa: BLE001 — a notification must never crash the app
        log.exception("posting the phone notification failed")
        return False


def transcribe(path: str, language: str) -> tuple[str, float]:
    """A recording, transcribed by the cloud (task 1636: on the phone every model call goes through the API)."""
    if not on_android():
        raise RuntimeError("the cloud transcription is the phone's; the desktop has its own whisper")
    from guppi.llm.cloud_media import transcribe as cloud_transcribe

    return cloud_transcribe(path, language)
