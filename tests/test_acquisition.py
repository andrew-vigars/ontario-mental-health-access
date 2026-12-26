import zipfile
from pathlib import Path

import pytest

from on_mentalhealth.acquisition.archives import extract_selected
from on_mentalhealth.acquisition.download import download_file
from on_mentalhealth.acquisition.sources import acquire_source


def test_selective_extraction(tmp_path):
    archive = tmp_path / "data.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("nested/required.csv", "a,b\n1,2\n")
        z.writestr("nested/unused.txt", "unused")
    outputs = extract_selected(archive, tmp_path / "extracted", ["required.csv"])
    assert [p.name for p in outputs] == ["required.csv"]
    assert outputs[0].read_text() == "a,b\n1,2\n"


@pytest.mark.parametrize("name", ["../outside.csv", "C:\\outside.csv", "nested/../../outside.csv"])
def test_reject_unsafe_archive(tmp_path, name):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(name, "bad")
    with pytest.raises(ValueError, match="Unsafe"):
        extract_selected(archive, tmp_path / "out", ["outside.csv"])


def test_reject_duplicate_archive_basename(tmp_path):
    archive = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("one/file.csv", "one")
        z.writestr("two/file.csv", "two")
    with pytest.raises(ValueError, match="Ambiguous"):
        extract_selected(archive, tmp_path / "out", ["file.csv"])


class FakeResponse:
    status_code = 200
    headers = {"Content-Length": "6"}

    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        yield self.data


def test_download_retries_partial_and_publishes_complete(tmp_path):
    responses = iter([FakeResponse(b"abc"), FakeResponse(b"abcdef")])
    path = tmp_path / "data.zip"
    download_file("https://example.invalid/test.zip", path, request_get=lambda *a, **k: next(responses),
                  max_retries=2, sleep=lambda _: None)
    assert path.read_bytes() == b"abcdef"
    assert not path.with_suffix(".zip.part").exists()
    with pytest.raises(FileExistsError):
        download_file("https://example.invalid/test.zip", path)


def test_offline_missing_source_does_not_download(tmp_path, monkeypatch):
    registry = tmp_path / "registry"
    registry.mkdir()
    registry.joinpath("bronze_sources.toml").write_bytes(
        Path("registry/bronze_sources.toml").read_bytes())
    monkeypatch.setattr("on_mentalhealth.acquisition.sources.download_file", lambda *a, **k: pytest.fail("Network attempted"))
    with pytest.raises(FileNotFoundError, match="Offline"):
        acquire_source(tmp_path, "statcan_population_2021", offline=True)
