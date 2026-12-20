"""Tests for compressed_pickle."""

import lzma
import pickle
import subprocess
import threading
from pathlib import Path
from typing import Dict, List

import pytest

import compressed_pickle
from compressed_pickle import XzCommandError, read_compressed_pickle, write_compressed_pickle

SampleObject = Dict[str, List[str]]


def build_sample_object(marker: str, row_count: int = 2000) -> SampleObject:
    """Build a synthetic object whose content depends on the marker."""
    return {"marker": [marker], "rows": [f"{marker}-{index}" for index in range(row_count)]}


def list_temp_files(directory: Path) -> List[str]:
    """List the names of leftover temporary files in a directory."""
    return [path.name for path in directory.iterdir() if path.name.endswith(".tmp")]


def test_round_trip_returns_an_equal_object(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    sample = build_sample_object("a")
    write_compressed_pickle(sample, str(target_path))
    assert read_compressed_pickle(str(target_path)) == sample


def test_omitted_path_means_the_default_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    default_path = tmp_path / "default.pkl.xz"
    monkeypatch.setattr(compressed_pickle, "DEFAULT_PICKLE_PATH", str(default_path))
    sample = build_sample_object("a")
    write_compressed_pickle(sample)
    assert default_path.exists()
    assert read_compressed_pickle() == sample


def test_a_path_of_none_means_the_default_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    default_path = tmp_path / "default.pkl.xz"
    monkeypatch.setattr(compressed_pickle, "DEFAULT_PICKLE_PATH", str(default_path))
    sample = build_sample_object("a")
    write_compressed_pickle(sample, None)
    assert read_compressed_pickle(None) == sample
    assert read_compressed_pickle(str(default_path)) == sample


def test_a_given_path_is_used_instead_of_the_default_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    default_path = tmp_path / "default.pkl.xz"
    monkeypatch.setattr(compressed_pickle, "DEFAULT_PICKLE_PATH", str(default_path))
    write_compressed_pickle(build_sample_object("a"), str(tmp_path / "given.pkl.xz"))
    assert not default_path.exists()
    assert (tmp_path / "given.pkl.xz").exists()


def test_relative_default_path_uses_the_working_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    sample = build_sample_object("a")
    write_compressed_pickle(sample)
    assert (tmp_path / compressed_pickle.DEFAULT_PICKLE_PATH).exists()
    assert read_compressed_pickle() == sample
    assert list_temp_files(tmp_path) == []


def test_writing_twice_gives_the_same_result_as_writing_once(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    sample = build_sample_object("a")
    write_compressed_pickle(sample, str(target_path))
    write_compressed_pickle(sample, str(target_path))
    assert read_compressed_pickle(str(target_path)) == sample
    assert [path.name for path in tmp_path.iterdir()] == ["sample.pkl.xz"]


def test_write_replaces_an_existing_target(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    write_compressed_pickle(build_sample_object("old"), str(target_path))
    write_compressed_pickle(build_sample_object("new"), str(target_path))
    assert read_compressed_pickle(str(target_path)) == build_sample_object("new")


def test_write_leaves_no_temporary_file_after_success(tmp_path: Path) -> None:
    write_compressed_pickle(build_sample_object("a"), str(tmp_path / "sample.pkl.xz"))
    assert list_temp_files(tmp_path) == []


def test_write_of_unpicklable_object_creates_no_target_and_no_temporary_file(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    with pytest.raises((pickle.PicklingError, AttributeError, TypeError)):
        write_compressed_pickle(lambda: None, str(target_path))
    assert not target_path.exists()
    assert list_temp_files(tmp_path) == []


def test_failed_write_keeps_the_previous_target_intact(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    write_compressed_pickle(build_sample_object("old"), str(target_path))
    with pytest.raises((pickle.PicklingError, AttributeError, TypeError)):
        write_compressed_pickle(lambda: None, str(target_path))
    assert read_compressed_pickle(str(target_path)) == build_sample_object("old")


def test_write_into_missing_directory_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        write_compressed_pickle(build_sample_object("a"), str(tmp_path / "missing" / "sample.pkl.xz"))


def test_written_file_passes_the_xz_integrity_test(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    write_compressed_pickle(build_sample_object("a"), str(target_path))
    assert subprocess.run(["xz", "--test", str(target_path)]).returncode == 0


def test_read_rejects_a_truncated_file_with_the_xz_message(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    write_compressed_pickle(build_sample_object("a", row_count=200000), str(target_path))
    truncated_path = tmp_path / "truncated.pkl.xz"
    complete_bytes = target_path.read_bytes()
    truncated_path.write_bytes(complete_bytes[: len(complete_bytes) // 2])
    with pytest.raises(XzCommandError, match="Unexpected end of input"):
        read_compressed_pickle(str(truncated_path))


def test_read_rejects_a_file_that_is_not_xz(tmp_path: Path) -> None:
    plain_path = tmp_path / "plain.pkl.xz"
    plain_path.write_bytes(pickle.dumps(build_sample_object("a")))
    with pytest.raises(XzCommandError, match="File format not recognized"):
        read_compressed_pickle(str(plain_path))


def test_read_rejects_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(XzCommandError, match="No such file"):
        read_compressed_pickle(str(tmp_path / "missing.pkl.xz"))


def test_read_rejects_an_empty_xz_file(tmp_path: Path) -> None:
    empty_path = tmp_path / "empty.pkl.xz"
    empty_path.write_bytes(lzma.compress(b""))
    with pytest.raises(EOFError):
        read_compressed_pickle(str(empty_path))


def test_read_rejects_xz_content_that_is_not_a_pickle(tmp_path: Path) -> None:
    text_path = tmp_path / "text.pkl.xz"
    text_path.write_bytes(lzma.compress(b"this is not a pickle " * 100000))
    with pytest.raises(pickle.UnpicklingError):
        read_compressed_pickle(str(text_path))


def test_read_rejects_data_after_the_pickled_object(tmp_path: Path) -> None:
    doubled_path = tmp_path / "doubled.pkl.xz"
    one_pickle = pickle.dumps(build_sample_object("a"))
    doubled_path.write_bytes(lzma.compress(one_pickle + one_pickle))
    with pytest.raises(pickle.UnpicklingError, match="after the end"):
        read_compressed_pickle(str(doubled_path))


def test_written_file_is_readable_by_the_lzma_module(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    sample = build_sample_object("a")
    write_compressed_pickle(sample, str(target_path))
    with lzma.open(target_path, "rb") as compressed_file:
        assert pickle.load(compressed_file) == sample


def test_file_written_by_the_lzma_module_is_readable(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    sample = build_sample_object("a")
    with lzma.open(target_path, "wb") as compressed_file:
        pickle.dump(sample, compressed_file)
    assert read_compressed_pickle(str(target_path)) == sample


def test_reader_never_sees_a_partial_file_while_a_writer_replaces_it(tmp_path: Path) -> None:
    target_path = tmp_path / "sample.pkl.xz"
    versions = [build_sample_object(str(number), row_count=50000) for number in range(4)]
    write_compressed_pickle(versions[0], str(target_path))

    def rewrite_target() -> None:
        for round_number in range(12):
            write_compressed_pickle(versions[round_number % len(versions)], str(target_path))

    writer = threading.Thread(target=rewrite_target)
    writer.start()
    read_count = 0
    while writer.is_alive():
        assert read_compressed_pickle(str(target_path)) in versions
        read_count += 1
    writer.join()
    assert read_count > 0
    assert list_temp_files(tmp_path) == []


def test_simultaneous_writers_to_different_targets_do_not_interfere(tmp_path: Path) -> None:
    numbers = [str(number) for number in range(8)]
    samples = {tmp_path / f"sample_{number}.pkl.xz": build_sample_object(number, row_count=50000) for number in numbers}
    writers = [threading.Thread(target=write_compressed_pickle, args=(obj, str(path))) for path, obj in samples.items()]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join()
    for path, sample in samples.items():
        assert read_compressed_pickle(str(path)) == sample
    assert list_temp_files(tmp_path) == []
