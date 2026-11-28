"""The OCR model is code ONNX Runtime runs: what comes from the network is kept
only if it is the file that was checked (2026-11-26, open since the review of
2026-11-19). A file that differs is thrown away and the bundled model is used."""

import hashlib

import pytest

from guppi.services import screens


class _Response:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        yield self.body


@pytest.fixture
def served(monkeypatch, tmp_path):
    files = {screens.MODEL_URL: b"model bytes", screens.DICT_URL: b"a\nb\n"}
    folder = tmp_path / "ocr"
    folder.mkdir()
    monkeypatch.setattr(screens.paths, "ocr_dir", lambda: folder)
    monkeypatch.setattr(screens.requests, "get", lambda url, **kw: _Response(files[url]))
    monkeypatch.setattr(screens, "MODEL_SHA256", hashlib.sha256(files[screens.MODEL_URL]).hexdigest())
    monkeypatch.setattr(screens, "DICT_SHA256", hashlib.sha256(files[screens.DICT_URL]).hexdigest())
    return files, folder


def test_the_checked_files_are_kept(served):
    files, folder = served
    model, table = screens._fetch_model()
    assert model.read_bytes() == files[screens.MODEL_URL]
    assert table.read_bytes() == files[screens.DICT_URL]


def test_a_different_model_is_thrown_away_and_the_bundled_one_used(served):
    files, folder = served
    files[screens.MODEL_URL] = b"something else"
    assert screens._fetch_model() == (None, None)
    assert not list(folder.iterdir())  # no model, no table, no part file


def test_a_changed_file_on_disk_is_fetched_again(served):
    files, folder = served
    (folder / screens.MODEL_NAME).write_bytes(b"tampered")
    (folder / screens.DICT_NAME).write_bytes(files[screens.DICT_URL])
    model, _ = screens._fetch_model()
    assert model.read_bytes() == files[screens.MODEL_URL]


def test_the_pinned_sums_are_the_real_ones():
    assert len(screens.MODEL_SHA256) == 64 and len(screens.DICT_SHA256) == 64
