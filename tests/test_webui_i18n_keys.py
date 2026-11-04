"""Every t("...") in the Vue frontend must exist in both languages.

The Python side has this test (test_i18n_keys.py); the frontend had none, so a
new panel could show a raw key like "stats.credits.total" without anything
failing. The keys are read out of the .vue files with a regex — the frontend is
plain JavaScript, and a parse would need a build step the test suite has no
reason to run.
"""

from __future__ import annotations

import pathlib
import re

import pytest

from mindunload import i18n

VUE_ROOT = pathlib.Path(__file__).resolve().parent.parent / "webui" / "src"

# t('key') and t("key") — the template literals backticks are not used for
# keys because those are computed (t(`item.type.${kind}`)).
_KEY = re.compile(r"""\bt\(\s*['"]([a-zA-Z0-9_.\-]+)['"]""")


def _literal_keys() -> set[str]:
    keys: set[str] = set()
    for path in VUE_ROOT.rglob("*.vue"):
        keys.update(_KEY.findall(path.read_text(encoding="utf-8")))
    for path in VUE_ROOT.rglob("*.js"):
        keys.update(_KEY.findall(path.read_text(encoding="utf-8")))
    return keys


@pytest.mark.parametrize("lang", sorted(i18n.TRANSLATIONS))
def test_every_frontend_key_is_translated(lang: str) -> None:
    missing = sorted(k for k in _literal_keys() if k not in i18n.TRANSLATIONS[lang])
    assert not missing, f"{lang} is missing: {missing}"


def test_the_frontend_uses_keys_at_all() -> None:
    """Guards against a broken regex silently finding nothing."""
    assert len(_literal_keys()) > 100
