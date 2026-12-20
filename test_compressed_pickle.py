"""Tests for compressed_pickle."""

import lzma
import pickle
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

import compressed_pickle
from compressed_pickle import XzCommandError, check_objs, load_obj, save_obj

SAMPLE_FILE_NAME = "sample.pkl.xz"


class NamedSample:
    """Synthetic object that carries its own file name."""

    def __init__(self, filename, rows):
        self.filename = filename
        self.rows = rows

    def __eq__(self, other):
        return isinstance(other, NamedSample) and vars(self) == vars(other)


def build_sample(marker, row_count=2000, filename=SAMPLE_FILE_NAME):
    """Build a synthetic object whose content depends on the marker."""
    return NamedSample(filename=filename, rows=[f"{marker}-{index}" for index in range(row_count)])


def build_unpicklable_sample():
    """Build an object that has a file name but cannot be pickled."""
    return SimpleNamespace(filename=SAMPLE_FILE_NAME, payload=lambda: None)


def list_temp_files(directory):
    """List the names of leftover temporary files in a directory."""
    return [path.name for path in directory.iterdir() if path.name.endswith(".tmp")]


def test_round_trip_returns_an_equal_object(tmp_path):
    sample = build_sample("a")
    save_obj(sample, str(tmp_path))
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == sample


def test_save_names_the_file_exactly_as_the_filename_attribute(tmp_path):
    save_obj(build_sample("a", filename="chosen_name.bin"), str(tmp_path))
    assert [path.name for path in tmp_path.iterdir()] == ["chosen_name.bin"]


def test_save_rejects_an_object_without_a_filename_attribute(tmp_path):
    with pytest.raises(ValueError, match="filename is None"):
        save_obj({"rows": ["a"]}, str(tmp_path))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("bad_filename", ["", 7, None, b"sample.pkl.xz"])
def test_save_rejects_a_filename_that_is_empty_or_not_a_string(tmp_path, bad_filename):
    with pytest.raises(ValueError, match="Cannot name a file"):
        save_obj(SimpleNamespace(filename=bad_filename), str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_omitted_directory_means_the_default_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(compressed_pickle, "DEFAULT_SAVE_DIR", str(tmp_path))
    monkeypatch.setattr(compressed_pickle, "DEFAULT_LOAD_DIR", str(tmp_path))
    sample = build_sample("a")
    save_obj(sample)
    assert (tmp_path / SAMPLE_FILE_NAME).exists()
    assert load_obj(SAMPLE_FILE_NAME) == sample


def test_a_directory_of_none_means_the_default_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(compressed_pickle, "DEFAULT_SAVE_DIR", str(tmp_path))
    monkeypatch.setattr(compressed_pickle, "DEFAULT_LOAD_DIR", str(tmp_path))
    sample = build_sample("a")
    save_obj(sample, None)
    assert load_obj(SAMPLE_FILE_NAME, None) == sample
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == sample


def test_a_given_directory_is_used_instead_of_the_default(tmp_path, monkeypatch):
    default_directory = tmp_path / "default"
    given_directory = tmp_path / "given"
    default_directory.mkdir()
    given_directory.mkdir()
    monkeypatch.setattr(compressed_pickle, "DEFAULT_SAVE_DIR", str(default_directory))
    save_obj(build_sample("a"), str(given_directory))
    assert list(default_directory.iterdir()) == []
    assert (given_directory / SAMPLE_FILE_NAME).exists()


def test_relative_default_directory_uses_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sample = build_sample("a")
    save_obj(sample)
    assert (tmp_path / SAMPLE_FILE_NAME).exists()
    assert load_obj(SAMPLE_FILE_NAME) == sample
    assert list_temp_files(tmp_path) == []


def test_save_and_load_defaults_are_separate_directories(tmp_path, monkeypatch):
    save_directory = tmp_path / "saved"
    load_directory = tmp_path / "loaded"
    save_directory.mkdir()
    load_directory.mkdir()
    monkeypatch.setattr(compressed_pickle, "DEFAULT_SAVE_DIR", str(save_directory))
    monkeypatch.setattr(compressed_pickle, "DEFAULT_LOAD_DIR", str(load_directory))
    save_obj(build_sample("a"))
    assert (save_directory / SAMPLE_FILE_NAME).exists()
    assert load_obj(SAMPLE_FILE_NAME) is None


def test_directories_are_accepted_by_keyword(tmp_path):
    sample = build_sample("a")
    save_obj(sample, save_dir=str(tmp_path))
    assert load_obj(SAMPLE_FILE_NAME, load_dir=str(tmp_path)) == sample


def test_saving_twice_gives_the_same_result_as_saving_once(tmp_path):
    sample = build_sample("a")
    save_obj(sample, str(tmp_path))
    save_obj(sample, str(tmp_path))
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == sample
    assert [path.name for path in tmp_path.iterdir()] == [SAMPLE_FILE_NAME]


def test_save_replaces_an_existing_file(tmp_path):
    save_obj(build_sample("old"), str(tmp_path))
    save_obj(build_sample("new"), str(tmp_path))
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == build_sample("new")


def test_save_leaves_no_temporary_file_after_success(tmp_path):
    save_obj(build_sample("a"), str(tmp_path))
    assert list_temp_files(tmp_path) == []


def test_save_of_unpicklable_object_creates_no_file_and_no_temporary_file(tmp_path):
    with pytest.raises((pickle.PicklingError, AttributeError, TypeError)):
        save_obj(build_unpicklable_sample(), str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_failed_save_keeps_the_previous_file_intact(tmp_path):
    save_obj(build_sample("old"), str(tmp_path))
    with pytest.raises((pickle.PicklingError, AttributeError, TypeError)):
        save_obj(build_unpicklable_sample(), str(tmp_path))
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == build_sample("old")
    assert list_temp_files(tmp_path) == []


def test_save_into_missing_directory_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        save_obj(build_sample("a"), str(tmp_path / "missing"))


def test_saved_file_passes_the_xz_integrity_test(tmp_path):
    save_obj(build_sample("a"), str(tmp_path))
    assert subprocess.run(["xz", "--test", str(tmp_path / SAMPLE_FILE_NAME)]).returncode == 0


def test_save_returns_true_when_the_file_is_written_and_verified(tmp_path):
    assert save_obj(build_sample("a"), str(tmp_path)) is True


def test_save_returns_false_and_keeps_the_previous_file_when_verification_fails(tmp_path, monkeypatch, capsys):
    save_obj(build_sample("old"), str(tmp_path))
    truncating_command = ["sh", "-c", "xz --compress --stdout | head -c 100"]
    monkeypatch.setattr(compressed_pickle, "XZ_COMPRESS_COMMAND", truncating_command)
    assert save_obj(build_sample("new", row_count=200000), str(tmp_path)) is False
    monkeypatch.undo()
    reported = capsys.readouterr().err
    assert SAMPLE_FILE_NAME in reported
    assert "Unexpected end of input" in reported
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == build_sample("old")
    assert list_temp_files(tmp_path) == []


def test_save_raises_when_the_xz_command_itself_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(compressed_pickle, "XZ_COMPRESS_COMMAND", ["xz", "--no-such-option"])
    with pytest.raises(XzCommandError):
        save_obj(build_sample("a"), str(tmp_path))
    assert list(tmp_path.iterdir()) == []


def test_load_skips_a_truncated_file_and_records_the_xz_message(tmp_path, capsys):
    save_obj(build_sample("a", row_count=200000), str(tmp_path))
    complete_bytes = (tmp_path / SAMPLE_FILE_NAME).read_bytes()
    (tmp_path / "truncated.pkl.xz").write_bytes(complete_bytes[: len(complete_bytes) // 2])
    assert load_obj("truncated.pkl.xz", str(tmp_path)) is None
    reported = capsys.readouterr().err
    assert "truncated.pkl.xz" in reported
    assert "Unexpected end of input" in reported


def test_load_skips_a_file_that_is_not_xz(tmp_path, capsys):
    (tmp_path / "plain.pkl.xz").write_bytes(pickle.dumps(build_sample("a")))
    assert load_obj("plain.pkl.xz", str(tmp_path)) is None
    assert "File format not recognized" in capsys.readouterr().err


def test_load_skips_an_empty_xz_file(tmp_path, capsys):
    (tmp_path / "empty.pkl.xz").write_bytes(lzma.compress(b""))
    assert load_obj("empty.pkl.xz", str(tmp_path)) is None
    assert "empty.pkl.xz" in capsys.readouterr().err


def test_load_skips_a_complete_xz_file_that_holds_a_truncated_pickle(tmp_path, capsys):
    one_pickle = pickle.dumps(build_sample("a"))
    (tmp_path / "short.pkl.xz").write_bytes(lzma.compress(one_pickle[: len(one_pickle) // 2]))
    assert load_obj("short.pkl.xz", str(tmp_path)) is None
    assert "short.pkl.xz" in capsys.readouterr().err


def test_load_skips_xz_content_that_is_not_a_pickle(tmp_path, capsys):
    (tmp_path / "text.pkl.xz").write_bytes(lzma.compress(b"this is not a pickle " * 100000))
    assert load_obj("text.pkl.xz", str(tmp_path)) is None
    assert "text.pkl.xz" in capsys.readouterr().err


def test_load_skips_a_file_with_data_after_the_pickled_object(tmp_path, capsys):
    one_pickle = pickle.dumps(build_sample("a"))
    (tmp_path / "doubled.pkl.xz").write_bytes(lzma.compress(one_pickle + one_pickle))
    assert load_obj("doubled.pkl.xz", str(tmp_path)) is None
    assert "after the end" in capsys.readouterr().err


def test_load_records_nothing_for_an_intact_file(tmp_path, capsys):
    save_obj(build_sample("a"), str(tmp_path))
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == build_sample("a")
    assert capsys.readouterr().err == ""


def test_load_returns_none_for_a_missing_file_and_reports_it(tmp_path, capsys):
    assert load_obj("missing.pkl.xz", str(tmp_path)) is None
    reported = capsys.readouterr().err
    assert "missing.pkl.xz" in reported
    assert "No such file" in reported


def test_load_returns_none_when_the_class_of_the_object_cannot_be_found(tmp_path, monkeypatch, capsys):
    save_obj(build_sample("a"), str(tmp_path))
    monkeypatch.delattr(sys.modules[__name__], "NamedSample")
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) is None
    assert "AttributeError" in capsys.readouterr().err


def test_load_returns_an_empty_object_as_itself_and_not_as_none(tmp_path):
    save_obj(NamedSample(filename=SAMPLE_FILE_NAME, rows=[]), str(tmp_path))
    loaded = load_obj(SAMPLE_FILE_NAME, str(tmp_path))
    assert loaded is not None
    assert loaded.rows == []


def test_load_does_not_swallow_a_keyboard_interrupt(tmp_path, monkeypatch):
    def interrupt(source_path):
        raise KeyboardInterrupt

    monkeypatch.setattr(compressed_pickle, "_load_obj_strictly", interrupt)
    with pytest.raises(KeyboardInterrupt):
        load_obj(SAMPLE_FILE_NAME, str(tmp_path))


def test_saved_file_is_readable_by_the_lzma_module(tmp_path):
    sample = build_sample("a")
    save_obj(sample, str(tmp_path))
    with lzma.open(tmp_path / SAMPLE_FILE_NAME, "rb") as compressed_file:
        assert pickle.load(compressed_file) == sample


def test_file_written_by_the_lzma_module_is_loadable(tmp_path):
    sample = build_sample("a")
    with lzma.open(tmp_path / SAMPLE_FILE_NAME, "wb") as compressed_file:
        pickle.dump(sample, compressed_file)
    assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) == sample


def test_loader_never_sees_a_partial_file_while_a_saver_replaces_it(tmp_path):
    versions = [build_sample(str(number), row_count=50000) for number in range(4)]
    save_obj(versions[0], str(tmp_path))

    def resave_versions():
        for round_number in range(12):
            save_obj(versions[round_number % len(versions)], str(tmp_path))

    saver = threading.Thread(target=resave_versions)
    saver.start()
    load_count = 0
    while saver.is_alive():
        assert load_obj(SAMPLE_FILE_NAME, str(tmp_path)) in versions
        load_count += 1
    saver.join()
    assert load_count > 0
    assert list_temp_files(tmp_path) == []


def test_simultaneous_savers_of_different_objects_do_not_interfere(tmp_path):
    samples = [build_sample(str(number), row_count=50000, filename=f"sample_{number}.pkl.xz") for number in range(8)]
    savers = [threading.Thread(target=save_obj, args=(sample, str(tmp_path))) for sample in samples]
    for saver in savers:
        saver.start()
    for saver in savers:
        saver.join()
    for sample in samples:
        assert load_obj(sample.filename, str(tmp_path)) == sample
    assert list_temp_files(tmp_path) == []


def write_check_fixtures(directory):
    """Write one file of each damage kind and return the complete bytes of the intact file."""
    save_obj(build_sample("a", row_count=200000, filename="intact.pkl.xz"), str(directory))
    complete_bytes = (directory / "intact.pkl.xz").read_bytes()
    (directory / "xz_cut.pkl.xz").write_bytes(complete_bytes[: len(complete_bytes) // 2])
    one_pickle = pickle.dumps(build_sample("a"))
    (directory / "pickle_cut.pkl.xz").write_bytes(lzma.compress(one_pickle[: len(one_pickle) // 2]))
    (directory / "doubled.pkl.xz").write_bytes(lzma.compress(one_pickle + one_pickle))
    return complete_bytes


def test_check_sorts_files_into_categories_by_the_layer_that_failed(tmp_path):
    write_check_fixtures(tmp_path)
    file_names = ["intact.pkl.xz", "xz_cut.pkl.xz", "pickle_cut.pkl.xz", "doubled.pkl.xz", "absent.pkl.xz"]
    results = check_objs(file_names, str(tmp_path))
    assert results["intact"] == ["intact.pkl.xz"]
    assert results["xz_damaged"] == ["xz_cut.pkl.xz"]
    assert results["pickle_damaged"] == ["pickle_cut.pkl.xz", "doubled.pkl.xz"]
    assert results["missing"] == ["absent.pkl.xz"]
    assert results["other"] == []


def test_check_puts_a_file_whose_class_cannot_be_found_in_other(tmp_path, monkeypatch):
    save_obj(build_sample("a"), str(tmp_path))
    monkeypatch.delattr(sys.modules[__name__], "NamedSample")
    results = check_objs([SAMPLE_FILE_NAME], str(tmp_path))
    assert results["other"] == [SAMPLE_FILE_NAME]
    assert results["intact"] == []


def test_check_prints_each_damaged_file_with_its_reason_and_the_counts(tmp_path, capsys):
    write_check_fixtures(tmp_path)
    check_objs(["intact.pkl.xz", "xz_cut.pkl.xz", "pickle_cut.pkl.xz"], str(tmp_path))
    printed = capsys.readouterr().out
    assert "xz_damaged: xz_cut.pkl.xz: " in printed
    assert "Unexpected end of input" in printed
    assert "pickle_damaged: pickle_cut.pkl.xz: " in printed
    assert printed.splitlines()[-5:] == ["intact: 1", "missing: 0", "xz_damaged: 1", "pickle_damaged: 1", "other: 0"]


def test_check_of_an_empty_list_returns_every_category_empty(tmp_path):
    results = check_objs([], str(tmp_path))
    assert results == {"intact": [], "missing": [], "xz_damaged": [], "pickle_damaged": [], "other": []}


def test_check_changes_no_file(tmp_path):
    write_check_fixtures(tmp_path)
    file_names = sorted(path.name for path in tmp_path.iterdir())
    bytes_before = {name: (tmp_path / name).read_bytes() for name in file_names}
    check_objs(file_names, str(tmp_path))
    assert sorted(path.name for path in tmp_path.iterdir()) == file_names
    assert {name: (tmp_path / name).read_bytes() for name in file_names} == bytes_before


def test_check_uses_the_default_load_directory_when_none_is_given(tmp_path, monkeypatch):
    monkeypatch.setattr(compressed_pickle, "DEFAULT_LOAD_DIR", str(tmp_path))
    save_obj(build_sample("a"), str(tmp_path))
    assert check_objs([SAMPLE_FILE_NAME])["intact"] == [SAMPLE_FILE_NAME]


def test_check_rejects_a_single_string_instead_of_a_list(tmp_path):
    with pytest.raises(TypeError, match="list of names"):
        check_objs(SAMPLE_FILE_NAME, str(tmp_path))
