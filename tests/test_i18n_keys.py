"""Every key the UI asks for must exist in both languages.

A missing key does not raise — `t()` returns the key itself, so the interface
quietly shows `chat.clear` where a label belongs. That happened once when an
edit moved the anchor a patch was keyed on, so it is worth a test.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from workplanner import i18n

UI_ROOT = pathlib.Path(__file__).resolve().parent.parent / "workplanner"


def _literal_keys() -> set[str]:
    """Every t("...") called with a literal, across the whole package."""
    keys: set[str] = set()
    for path in UI_ROOT.rglob("*.py"):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "t"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                keys.add(node.args[0].value)
    return keys


@pytest.mark.parametrize("lang", sorted(i18n.TRANSLATIONS))
def test_every_literal_key_is_translated(lang: str) -> None:
    missing = sorted(k for k in _literal_keys() if k not in i18n.TRANSLATIONS[lang])
    assert not missing, f"{lang} is missing: {missing}"


def test_both_languages_carry_the_same_keys() -> None:
    de, en = set(i18n.TRANSLATIONS["de"]), set(i18n.TRANSLATIONS["en"])
    assert not de ^ en, f"only in one language: {sorted(de ^ en)}"
