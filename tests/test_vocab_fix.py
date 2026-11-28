"""The user's vocabulary as a correction after whisper on the NPU, which takes no hints (E75).

A transcript word that is not a real German word and sounds like one of the user's own words (same Kölner Phonetik
code, about as long, half alike) becomes that word — "Miller" → "Müller", "Relunge" → "Relaunch". A real word is never
touched ("Fehler" sounds like "Flyer"), and without a word list there is no correction at all.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from guppi.services import vocab_fix, whisper_npu


@pytest.fixture
def words(monkeypatch):
    """A small German word list instead of the system's."""
    listed = {"fehler", "bäcker", "medien", "kommt", "morgen", "druck", "gehen", "wegen", "dem", "die", "für", "in"}
    monkeypatch.setattr(vocab_fix, "dictionary", lambda: listed)
    return listed


def test_words_that_sound_alike_share_a_code():
    assert vocab_fix.koeln("Miller") == vocab_fix.koeln("Müller") == "657"
    assert vocab_fix.koeln("Relunge") == vocab_fix.koeln("Relaunch") == "7564"
    assert vocab_fix.koeln("Fehler") == vocab_fix.koeln("Flyer") == "357"


def test_a_misheard_name_becomes_the_user_s_word(words):
    vocab = ["Müller", "Relaunch", "Flyer"]

    assert vocab_fix.fix("Die Flyer für Miller gehen morgen in Druck.", vocab) == \
        "Die Flyer für Müller gehen morgen in Druck."
    assert vocab_fix.fix("wegen dem Relunge", vocab) == "wegen dem Relaunch"


def test_a_real_word_is_never_corrected(words):
    """Measured on the user's real entries: without this, 85 of 154 changes turned "Fehler" into "Flyer"."""
    assert vocab_fix.fix("Fehler im Bericht", ["Flyer"]) == "Fehler im Bericht"


def test_short_words_and_two_candidates_stay(words):
    assert vocab_fix.fix("Jahr", ["Jour"]) == "Jahr"  # under six letters: too many look-alikes
    assert vocab_fix.fix("Miller", ["Müller", "Mollar"]) == "Miller"  # two candidates: not ours to pick


def test_without_a_word_list_nothing_is_corrected(monkeypatch):
    monkeypatch.setattr(vocab_fix, "dictionary", lambda: set())

    assert vocab_fix.fix("Fehler und Miller", ["Flyer", "Müller"]) == "Fehler und Miller"


def test_the_vocabulary_is_the_capitalised_title_words_of_the_hint():
    hint = "Druckfreigabe, Flyer, Herrn, Weber, Jour, kunden, druck"

    assert vocab_fix.vocabulary_of(hint) == ["Druckfreigabe", "Flyer", "Weber", "Jour"]


def test_the_npu_corrects_its_segments_with_the_hint_it_cannot_take(words, monkeypatch, tmp_path):
    class Pipeline:
        def __init__(self, *args, **kwargs):
            pass

        def generate(self, samples, **config):
            return SimpleNamespace(chunks=[SimpleNamespace(start_ts=0.0, end_ts=1.0, text=" Miller kommt morgen.")])

    (tmp_path / "whisper-x-int8-ov").mkdir()
    monkeypatch.setattr(whisper_npu, "model_dir", lambda name: tmp_path / f"whisper-{name}-int8-ov")
    monkeypatch.setattr(whisper_npu, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr(whisper_npu, "_pipeline_class", lambda: Pipeline)
    monkeypatch.setattr(whisper_npu, "_speech_spans", lambda audio, options: [(0, 16000)])
    model = whisper_npu.NpuWhisper("x")

    segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="de", hotwords="Müller, Angebot")

    assert [s.text for s in segments] == ["Müller kommt morgen."]
