"""The in-app FAQ: one ordered list in the backend, texts in both languages."""

import pytest

from guppi import i18n
from guppi.web.faq import FAQ_GROUPS, build_faq

LANGUAGES = sorted(i18n.TRANSLATIONS)


def _keys() -> list[str]:
    keys = ["faq.subtitle"]
    for group, questions in FAQ_GROUPS:
        keys.append(f"faq.{group}.title")
        for question in questions:
            keys += [f"faq.{group}.{question}.q", f"faq.{group}.{question}.a"]
    return keys


def test_every_group_has_questions_and_no_key_repeats():
    assert FAQ_GROUPS
    assert all(questions for _, questions in FAQ_GROUPS)
    groups = [group for group, _ in FAQ_GROUPS]
    assert len(groups) == len(set(groups))
    for _, questions in FAQ_GROUPS:
        assert len(questions) == len(set(questions))


@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_text_exists_and_is_not_empty(lang):
    table = i18n.TRANSLATIONS[lang]
    for key in _keys():
        assert table.get(key, "").strip(), f"{lang}: {key}"


def test_no_faq_text_is_left_without_an_entry_in_the_list():
    listed = set(_keys())
    for lang in LANGUAGES:
        # A phone wording ("….phone") belongs to the entry it words differently.
        stray = {k.removesuffix(i18n.PHONE_SUFFIX) for k in i18n.TRANSLATIONS[lang] if k.startswith("faq.")} - listed
        assert not stray, f"{lang}: {sorted(stray)}"


def test_the_old_guide_texts_are_gone():
    for lang in LANGUAGES:
        assert not [k for k in i18n.TRANSLATIONS[lang] if k.startswith("guide.")]


@pytest.mark.parametrize("lang", LANGUAGES)
def test_build_follows_the_list_order(lang):
    previous = i18n.get_language()
    i18n.set_language(lang)
    try:
        faq = build_faq()
    finally:
        i18n.set_language(previous)
    assert faq["subtitle"] == i18n.TRANSLATIONS[lang]["faq.subtitle"]
    assert [g["key"] for g in faq["groups"]] == [g for g, _ in FAQ_GROUPS]
    for group, (_, questions) in zip(faq["groups"], FAQ_GROUPS, strict=True):
        assert [i["key"] for i in group["items"]] == list(questions)
        assert group["title"]
        assert all(i["question"] and i["answer"] for i in group["items"])
