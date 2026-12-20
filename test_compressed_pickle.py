"""Tests for compressed_pickle."""

import lzma
import pickle
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import List

import pytest

import compressed_pickle
from compressed_pickle import XzCommandError, load_compressed_pickle, save_compressed_pickle

SAMPLE_FILE_NAME: str = "sample.pkl.xz"


@dataclass
class NamedSample:
    """Synthetic object that carries its own file name."""

    filename: str
    rows: List[str]


def build_sample(marker: str, row_count: int = 2000, filename: str = SAMPLE_FILE_NAME) -> NamedSample:
    """Build a synthetic object whose content depends on the marker."""
    return NamedSample(filename=filename, rows=[f"{marker}-{index}" for index in range(row_count)])


def build_unpicklable_sample() -> SimpleNamespace:
    """Build an object that has a file name but cannot be pickled."""
    return SimpleNamespace(filename=SAMPLE_FILE_NAME, payload=lambda: None)


def list_temp_files(directory: Path) -> List[str]:
    """List the names of leftover temporary files in a directory."""
    return [path.name for path in directory.iterdir() if path.name.endswith(".tmp")]


def test_round_trip_returns_an_equal_object(tmp_path: Path) -> None:
    sample = build_sample("a")
    save_compressed_pickle(sample, str(tmp_path))
    assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) == sample


def test_save_names_the_file_exactly_as_the_filename_attribute(tmp_path: Path) -> None:
    save_compressed_pickle(build_sample("a", filename="chosen_name.bin"), str(tmp_path))
    assert [path.name for path in tmp_path.iterdir()] == ["chosen_name.bin"]


def test_save_rejects_an_object_without_a_filename_attribute(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="filename is None"):
        save_compressed_pickle({"rows": ["a"]}, str(tmp_path))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("bad_filename", ["", 7, None, b"sample.pkl.xz"])
def test_save_rejects_a_filename_that_is_empty_or_not_a_string(tmp_path: Path, bad_filename: object) -> None:
    with pytest.raises(ValueError, match="Cannot name a file"):
        save_compressed_pickle(SimpleNamespace(filename=bad_filename), str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_omitted_directory_means_the_default_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compressed_pickle, "DEFAULT_DIRECTORY_PATH", str(tmp_path))
    sample = build_sample("a")
    save_compressed_pickle(sample)
    assert (tmp_path / SAMPLE_FILE_NAME).exists()
    assert load_compressed_pickle(SAMPLE_FILE_NAME) == sample


def test_a_directory_of_none_means_the_default_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compressed_pickle, "DEFAULT_DIRECTORY_PATH", str(tmp_path))
    sample = build_sample("a")
    save_compressed_pickle(sample, None)
    assert load_compressed_pickle(SAMPLE_FILE_NAME, None) == sample
    assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) == sample


def test_a_given_directory_is_used_instead_of_the_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    default_directory = tmp_path / "default"
    given_directory = tmp_path / "given"
    default_directory.mkdir()
    given_directory.mkdir()
    monkeypatch.setattr(compressed_pickle, "DEFAULT_DIRECTORY_PATH", str(default_directory))
    save_compressed_pickle(build_sample("a"), str(given_directory))
    assert list(default_directory.iterdir()) == []
    assert (given_directory / SAMPLE_FILE_NAME).exists()


def test_relative_default_directory_uses_the_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    sample = build_sample("a")
    save_compressed_pickle(sample)
    assert (tmp_path / SAMPLE_FILE_NAME).exists()
    assert load_compressed_pickle(SAMPLE_FILE_NAME) == sample
    assert list_temp_files(tmp_path) == []


def test_saving_twice_gives_the_same_result_as_saving_once(tmp_path: Path) -> None:
    sample = build_sample("a")
    save_compressed_pickle(sample, str(tmp_path))
    save_compressed_pickle(sample, str(tmp_path))
    assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) == sample
    assert [path.name for path in tmp_path.iterdir()] == [SAMPLE_FILE_NAME]


def test_save_replaces_an_existing_file(tmp_path: Path) -> None:
    save_compressed_pickle(build_sample("old"), str(tmp_path))
    save_compressed_pickle(build_sample("new"), str(tmp_path))
    assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) == build_sample("new")


def test_save_leaves_no_temporary_file_after_success(tmp_path: Path) -> None:
    save_compressed_pickle(build_sample("a"), str(tmp_path))
    assert list_temp_files(tmp_path) == []


def test_save_of_unpicklable_object_creates_no_file_and_no_temporary_file(tmp_path: Path) -> None:
    with pytest.raises((pickle.PicklingError, AttributeError, TypeError)):
        save_compressed_pickle(build_unpicklable_sample(), str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_failed_save_keeps_the_previous_file_intact(tmp_path: Path) -> None:
    save_compressed_pickle(build_sample("old"), str(tmp_path))
    with pytest.raises((pickle.PicklingError, AttributeError, TypeError)):
        save_compressed_pickle(build_unpicklable_sample(), str(tmp_path))
    assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) == build_sample("old")
    assert list_temp_files(tmp_path) == []


def test_save_into_missing_directory_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        save_compressed_pickle(build_sample("a"), str(tmp_path / "missing"))


def test_saved_file_passes_the_xz_integrity_test(tmp_path: Path) -> None:
    save_compressed_pickle(build_sample("a"), str(tmp_path))
    assert subprocess.run(["xz", "--test", str(tmp_path / SAMPLE_FILE_NAME)]).returncode == 0


def test_load_rejects_a_truncated_file_with_the_xz_message(tmp_path: Path) -> None:
    save_compressed_pickle(build_sample("a", row_count=200000), str(tmp_path))
    complete_bytes = (tmp_path / SAMPLE_FILE_NAME).read_bytes()
    (tmp_path / "truncated.pkl.xz").write_bytes(complete_bytes[: len(complete_bytes) // 2])
    with pytest.raises(XzCommandError, match="Unexpected end of input"):
        load_compressed_pickle("truncated.pkl.xz", str(tmp_path))


def test_load_rejects_a_file_that_is_not_xz(tmp_path: Path) -> None:
    (tmp_path / "plain.pkl.xz").write_bytes(pickle.dumps(build_sample("a")))
    with pytest.raises(XzCommandError, match="File format not recognized"):
        load_compressed_pickle("plain.pkl.xz", str(tmp_path))


def test_load_rejects_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(XzCommandError, match="No such file"):
        load_compressed_pickle("missing.pkl.xz", str(tmp_path))


def test_load_rejects_an_empty_xz_file(tmp_path: Path) -> None:
    (tmp_path / "empty.pkl.xz").write_bytes(lzma.compress(b""))
    with pytest.raises(EOFError):
        load_compressed_pickle("empty.pkl.xz", str(tmp_path))


def test_load_rejects_xz_content_that_is_not_a_pickle(tmp_path: Path) -> None:
    (tmp_path / "text.pkl.xz").write_bytes(lzma.compress(b"this is not a pickle " * 100000))
    with pytest.raises(pickle.UnpicklingError):
        load_compressed_pickle("text.pkl.xz", str(tmp_path))


def test_load_rejects_data_after_the_pickled_object(tmp_path: Path) -> None:
    one_pickle = pickle.dumps(build_sample("a"))
    (tmp_path / "doubled.pkl.xz").write_bytes(lzma.compress(one_pickle + one_pickle))
    with pytest.raises(pickle.UnpicklingError, match="after the end"):
        load_compressed_pickle("doubled.pkl.xz", str(tmp_path))


def test_saved_file_is_readable_by_the_lzma_module(tmp_path: Path) -> None:
    sample = build_sample("a")
    save_compressed_pickle(sample, str(tmp_path))
    with lzma.open(tmp_path / SAMPLE_FILE_NAME, "rb") as compressed_file:
        assert pickle.load(compressed_file) == sample


def test_file_written_by_the_lzma_module_is_loadable(tmp_path: Path) -> None:
    sample = build_sample("a")
    with lzma.open(tmp_path / SAMPLE_FILE_NAME, "wb") as compressed_file:
        pickle.dump(sample, compressed_file)
    assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) == sample


def test_loader_never_sees_a_partial_file_while_a_saver_replaces_it(tmp_path: Path) -> None:
    versions = [build_sample(str(number), row_count=50000) for number in range(4)]
    save_compressed_pickle(versions[0], str(tmp_path))

    def resave_versions() -> None:
        for round_number in range(12):
            save_compressed_pickle(versions[round_number % len(versions)], str(tmp_path))

    saver = threading.Thread(target=resave_versions)
    saver.start()
    load_count = 0
    while saver.is_alive():
        assert load_compressed_pickle(SAMPLE_FILE_NAME, str(tmp_path)) in versions
        load_count += 1
    saver.join()
    assert load_count > 0
    assert list_temp_files(tmp_path) == []


def test_simultaneous_savers_of_different_objects_do_not_interfere(tmp_path: Path) -> None:
    samples = [build_sample(str(number), row_count=50000, filename=f"sample_{number}.pkl.xz") for number in range(8)]
    savers = [threading.Thread(target=save_compressed_pickle, args=(sample, str(tmp_path))) for sample in samples]
    for saver in savers:
        saver.start()
    for saver in savers:
        saver.join()
    for sample in samples:
        assert load_compressed_pickle(sample.filename, str(tmp_path)) == sample
    assert list_temp_files(tmp_path) == []
