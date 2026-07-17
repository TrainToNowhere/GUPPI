"""The push-to-talk combo tracker is pure logic — testable without pynput/audio."""

from workplanner.services.voice import _PushToTalkHotKey


def tracker() -> tuple[_PushToTalkHotKey, list[str]]:
    events: list[str] = []
    hotkey = _PushToTalkHotKey(
        {"ctrl", "alt"}, lambda: events.append("start"), lambda: events.append("stop")
    )
    return hotkey, events


def test_records_between_full_combo_and_first_release():
    hotkey, events = tracker()
    hotkey.press("ctrl")
    assert events == []  # partial combo
    hotkey.press("alt")
    assert events == ["start"]
    hotkey.release("alt")
    assert events == ["start", "stop"]
    hotkey.release("ctrl")
    assert events == ["start", "stop"]  # releasing the rest changes nothing


def test_key_repeat_does_not_restart_recording():
    hotkey, events = tracker()
    hotkey.press("ctrl")
    hotkey.press("alt")
    hotkey.press("alt")  # the OS repeats presses while the key is held down
    hotkey.press("ctrl")
    assert events == ["start"]


def test_combo_can_be_used_again():
    hotkey, events = tracker()
    for _ in range(2):
        hotkey.press("ctrl")
        hotkey.press("alt")
        hotkey.release("alt")
        hotkey.release("ctrl")
    assert events == ["start", "stop", "start", "stop"]


def test_unrelated_keys_are_ignored():
    hotkey, events = tracker()
    hotkey.press("x")
    hotkey.release("x")
    hotkey.press("ctrl")
    hotkey.press("x")
    hotkey.press("alt")
    assert events == ["start"]
    hotkey.release("x")
    assert events == ["start"]  # a key outside the combo must not stop the recording
