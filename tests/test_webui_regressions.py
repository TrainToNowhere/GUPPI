"""String-level guards for frontend behaviour that has no unit-test runner.

The Vue components cannot be mounted without a browser or new dependencies, so
these assert that the code paths of fixed review findings stay in place. The
pure modules are tested with Node (webui/tests, run by `make test`).
"""

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "webui" / "src"


def _read(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def test_closing_the_chat_stops_a_running_recording() -> None:
    chat = _read("components/chat/ChatPanel.vue")
    unmount = chat[chat.index("onUnmounted(") :]
    assert "releaseRecorder()" in unmount  # the panel hands the cleanup to the recorder
    assert "unmounted = true" in unmount
    recorder = _read("composables/useChatRecorder.js")
    release = recorder[recorder.index("function release()") :]
    assert "stopRecorder()" in release  # onstop releases the mic and uploads


def test_notes_escape_does_not_discard() -> None:
    detail = _read("components/entries/EntryDetail.vue")
    assert '@keydown.esc="cancel"' not in detail
    assert "if (editing.value) save()" in detail


def test_entry_switch_saves_pending_edits() -> None:
    editor = _read("editor.js")
    assert "mayLeaveEditor" in editor
    assert "setEditorGuard(mayLeave)" in _read("components/entries/EntryDetail.vue")


def test_source_links_are_http_only() -> None:
    assert "isHttpUrl(source.url)" in _read("components/chat/ChatAnswerBubble.vue")


def test_bootstrap_error_is_not_injected_as_html() -> None:
    assert "innerHTML" not in _read("App.vue")


def test_password_settings_never_fill_the_input() -> None:
    settings = _read("views/SettingsView.vue")
    assert "secret ? '' :" in settings
    assert "field.kind !== 'password'" in settings
