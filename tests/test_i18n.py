"""Guards for the translation tables (no literals in UI code, plan §10)."""

import re
from pathlib import Path

from workplanner.i18n import TRANSLATIONS

UI_DIR = Path(__file__).resolve().parent.parent / "workplanner"


def test_both_languages_define_the_same_keys():
    assert TRANSLATIONS["de"].keys() == TRANSLATIONS["en"].keys()


# t("some.key") or t("some.key", n=1) — keys built by concatenation are
# excluded here on purpose and covered by the dynamic-family test below.
LITERAL_KEY_RE = re.compile(r"""\bt\(\s*["']([a-zA-Z0-9._]+)["']\s*[,)]""")


def test_every_key_used_in_code_exists():
    used = set()
    for path in UI_DIR.rglob("*.py"):
        used |= set(LITERAL_KEY_RE.findall(path.read_text(encoding="utf-8")))
    missing = sorted(key for key in used if key not in TRANSLATIONS["en"])
    assert missing == []


def test_dynamic_key_families_are_complete():
    from workplanner.db.models import CaptureMode, ItemType, Priority

    for mode in CaptureMode:
        assert f"chat.mode.{mode.value}" in TRANSLATIONS["en"]
    for item_type in ItemType:
        assert f"item.type.{item_type.value}" in TRANSLATIONS["en"]
    for priority in Priority:
        assert f"item.priority.{priority.value}" in TRANSLATIONS["en"]
    for kind in ("DUPLICATE", "OBSOLETE", "DONE"):
        assert f"cleanup.kind.{kind}" in TRANSLATIONS["en"]
