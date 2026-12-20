"""Store Python objects as xz-compressed pickle files.

Each object is saved to its own file in a directory. The file name is
the object's filename attribute. The xz command-line tool does the
compression. Python streams the pickle through a pipe, so no
uncompressed copy is written to disk or held in memory. POSIX only.
"""

import contextlib
import os
import pickle
import signal
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

XZ_COMPRESS_COMMAND = ["xz", "--compress", "--stdout", "--threads=0"]
XZ_DECOMPRESS_COMMAND = ["xz", "--decompress", "--stdout"]
XZ_TEST_COMMAND = ["xz", "--test"]
XZ_ACCEPTED_EXIT_STATUSES = (0, -signal.SIGPIPE)
DEFAULT_SAVE_DIR = "."
DEFAULT_LOAD_DIR = "."
CHECK_CATEGORIES = ("intact", "missing", "xz_damaged", "pickle_damaged", "other")


class XzCommandError(RuntimeError):
    """The xz command exited with an error while writing or reading a file."""



def _resolve_directory(given_dir, default_dir):
    """Return the given directory, or the default directory when none is given.

    The callers pass the default at call time and do not bind it in the
    public signatures, so a change to DEFAULT_SAVE_DIR or
    DEFAULT_LOAD_DIR after import takes effect.

    Args:
        given_dir (str, optional): Directory given by the caller, or None.
        default_dir (str): Directory to use when none is given.
    Returns:
        pathlib.Path: The directory to use.
    """
    return Path(default_dir if given_dir is None else given_dir)


def _get_file_name(obj):
    """Return the file name of an object, taken from its filename attribute.

    An object without a usable filename is rejected rather than given a
    made-up name, because objects saved under a shared fallback name
    would overwrite each other silently.

    Args:
        obj (object): Object to name a file for.
    Returns:
        str: The file name, exactly as the attribute gives it.
    Raises:
        ValueError: If the attribute is missing, is not a string or is empty.
    """
    file_name = getattr(obj, "filename", None)
    if not isinstance(file_name, str) or not file_name:
        raise ValueError(f"Cannot name a file for a {type(obj).__name__} object: its filename is {file_name!r}")
    return file_name


def _raise_if_xz_failed(xz_process, error_file, path, cause):
    """Raise XzCommandError with xz's own message when xz exited with an error.

    A status of minus SIGPIPE is accepted along with zero. It means xz was
    stopped because the reader closed the pipe after a pickle error, so
    the pickle error is the real cause and must not be masked.

    Args:
        xz_process (subprocess.Popen): Finished xz process.
        error_file (file object): Binary file that received xz's standard error.
        path (pathlib.Path): File xz was writing or reading, named in the message.
        cause (Exception, optional): Earlier exception that the xz failure explains, or None.
    Raises:
        XzCommandError: If xz exited with any other status.
    """
    if xz_process.returncode in XZ_ACCEPTED_EXIT_STATUSES:
        return
    error_file.seek(0)
    error_text = error_file.read().decode(errors="replace").strip()
    raise XzCommandError(f"xz exited with status {xz_process.returncode} for {path}: {error_text}") from cause


def _send_pickle_to_xz(obj, xz_process):
    """Stream the pickle of an object into a running xz process and wait for xz to exit.

    BrokenPipeError is suppressed because it only means xz exited before
    reading everything. The caller then reports xz's exit status and
    message, which name the real cause. The pipe is closed and xz is
    awaited even when pickling fails, so no xz process is left running.

    Args:
        obj (object): Object to pickle.
        xz_process (subprocess.Popen): Running xz process whose standard input is a pipe.
    """
    try:
        with contextlib.suppress(BrokenPipeError):
            pickle.dump(obj, xz_process.stdin, protocol=pickle.HIGHEST_PROTOCOL)
    finally:
        with contextlib.suppress(BrokenPipeError):
            xz_process.stdin.close()
        xz_process.wait()


def _receive_pickle_from_xz(xz_process):
    """Load one pickled object from a running xz process and wait for xz to exit.

    After the object is loaded, the output is read once more to confirm
    it has ended. This makes the pickle the whole content of the file:
    silently ignoring extra data would drop whatever it holds. It also
    means xz has finished writing before the pipe is closed, so its exit
    status reflects the file and not the closed pipe.

    Args:
        xz_process (subprocess.Popen): Running xz process whose standard output is a pipe.
    Returns:
        object: The unpickled object.
    Raises:
        pickle.UnpicklingError: If data follows the pickled object.
    """
    try:
        obj = pickle.load(xz_process.stdout)
        if xz_process.stdout.read(1):
            raise pickle.UnpicklingError("data found after the end of the pickled object")
        return obj
    finally:
        xz_process.stdout.close()
        xz_process.wait()


def _get_integrity_fault(path):
    """Run the xz integrity test on a file and describe the fault if the file fails it.

    The test decompresses the whole file and discards the output, so it
    catches a file that was cut short or corrupted while it was written.

    Args:
        path (pathlib.Path): Compressed file to test.
    Returns:
        str: What xz reported, or None if the file passed the test.
    """
    command = XZ_TEST_COMMAND + [str(path)]
    completed = subprocess.run(command, stderr=subprocess.PIPE)
    if completed.returncode == 0:
        return None
    error_text = completed.stderr.decode(errors="replace").strip()
    return f"xz exited with status {completed.returncode}: {error_text}"


def _load_obj_strictly(source_path):
    """Load an object from an xz-compressed pickle file, raising on any failure.

    xz decompresses to a pipe and the object is unpickled from that pipe
    as the data arrives. When unpickling fails because xz failed, for
    example on a truncated file, the xz error is raised with the pickle
    error as its cause, because the xz message names the real problem.

    Args:
        source_path (pathlib.Path): Compressed file to read.
    Returns:
        object: The stored object.
    Raises:
        XzCommandError: If xz exits with an error.
        pickle.UnpicklingError: If the decompressed data is not exactly one pickled object.
        EOFError: If the decompressed data is empty.
    """
    command = XZ_DECOMPRESS_COMMAND + [str(source_path)]
    with tempfile.TemporaryFile() as error_file:
        xz_process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=error_file)
        try:
            obj = _receive_pickle_from_xz(xz_process)
        except (EOFError, pickle.UnpicklingError) as error:
            _raise_if_xz_failed(xz_process, error_file, source_path, cause=error)
            raise
        _raise_if_xz_failed(xz_process, error_file, source_path, cause=None)
    return obj


def _classify_file(source_path):
    """Load one file and sort it into a check category.

    The file is loaded the same way load_obj loads it, so the category
    says what load_obj would meet. The loaded object is discarded. The
    categories are split by the layer that failed, because that says how
    the file was damaged: "xz_damaged" means xz could not decompress the
    file, for example because xz was stopped before it finished writing
    it, and "pickle_damaged" means xz decompressed it but the data is not
    exactly one complete pickled object, for example because the pickle
    was compressed before it was fully written. "other" covers errors
    that are not a fault of the file, such as a class that cannot be
    imported.

    Args:
        source_path (pathlib.Path): Compressed file to check.
    Returns:
        tuple: The category (str) and the reason (str). The reason is
            empty for an intact file.
    """
    if not source_path.is_file():
        return "missing", "no such file"
    try:
        _load_obj_strictly(source_path)
    except XzCommandError as error:
        return "xz_damaged", str(error)
    except (EOFError, pickle.UnpicklingError) as error:
        return "pickle_damaged", f"{type(error).__name__}: {error}"
    except Exception as error:  # Deliberately broad: unpickling runs code from the object's classes.
        return "other", f"{type(error).__name__}: {error}"
    return "intact", ""


def save_obj(obj, save_dir=None):
    """Pickle an object and save it as an xz-compressed file named by the object.

    The file name is the object's filename attribute and the file is
    placed in the directory. The pickle is streamed into xz, and xz
    writes to a uniquely named temporary file beside the target. The call
    returns only after xz has exited. The temporary file then has to pass
    the xz integrity test, so a file that was cut short never becomes the
    target. This costs one extra decompression of every file, which is
    much faster than the compression. The temporary file is renamed onto
    the target only if xz and the test succeeded, and the rename is
    atomic, so a reader sees either the previous file or the complete
    new one and never a partial file. The temporary file is in the
    target's directory because a rename is only atomic within one
    filesystem. Its unique name keeps simultaneous writers from
    colliding. On any failure the temporary file is removed and an
    existing target is left untouched. The result of the integrity test
    is returned as a Boolean, and a failed test is also reported with
    one line on standard error. Every other failure raises, because it
    is a fault of the object, the directory or the xz command and not of
    the written file.

    Args:
        obj (object): Object to save. It must be picklable and have a filename attribute.
        save_dir (str, optional): Directory to save into. DEFAULT_SAVE_DIR
            is used when it is None.
    Returns:
        bool: True if the file was written and passed the integrity test.
            False if it failed the test, in which case nothing was replaced.
    Raises:
        ValueError: If the object has no usable filename attribute.
        XzCommandError: If xz exits with an error while compressing.
    """
    target_path = _resolve_directory(save_dir, DEFAULT_SAVE_DIR) / _get_file_name(obj)
    temp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temp_path, "wb") as temp_file, tempfile.TemporaryFile() as error_file:
            pipe = subprocess.PIPE
            xz_process = subprocess.Popen(XZ_COMPRESS_COMMAND, stdin=pipe, stdout=temp_file, stderr=error_file)
            _send_pickle_to_xz(obj, xz_process)
            _raise_if_xz_failed(xz_process, error_file, target_path, cause=None)
        fault = _get_integrity_fault(temp_path)
        if fault is None:
            os.replace(temp_path, target_path)
    finally:
        temp_path.unlink(missing_ok=True)
    if fault is not None:
        print(f"Could not save {target_path}: the new file failed the integrity test: {fault}", file=sys.stderr)
    return fault is None


def load_obj(file_name, load_dir=None):
    """Load an object from an xz-compressed pickle file, or return None if that fails.

    The caller gets either the stored object or None, and never an
    exception from the load itself, so one bad file does not stop a run
    over many files. Every failure is reported with one line on standard
    error that names the file and the reason: a missing file, a file xz
    cannot decompress because it was cut short, data that is not exactly
    one pickled object, or a class that cannot be imported. The report is
    a plain print and not a logging call, so it does not depend on how
    logging is set up in the calling code. All exception types are
    caught because rebuilding an object runs code from its classes,
    which can raise anything, so a list of expected types could not be
    complete. Interrupts such as Ctrl-C are not caught. The caller must
    compare the result with None using "is None": a stored object can be
    empty and still be valid, and a stored None cannot be told apart from
    a failed load. The file on disk is never changed, so any number of
    readers can use it at once. Only load files from a trusted source:
    unpickling can run code contained in the file.

    Args:
        file_name (str): Name of the compressed file, as in the object's filename attribute.
        load_dir (str, optional): Directory that holds the file.
            DEFAULT_LOAD_DIR is used when it is None.
    Returns:
        object: The stored object, or None if it could not be loaded.
    """
    source_path = _resolve_directory(load_dir, DEFAULT_LOAD_DIR) / file_name
    try:
        return _load_obj_strictly(source_path)
    except Exception as error:  # Deliberately broad: see the docstring.
        print(f"Could not load {source_path}: {type(error).__name__}: {error}", file=sys.stderr)
        return None


def check_objs(file_names, load_dir=None):
    """Load every file in a list and report which are intact and which are damaged.

    Each file is loaded in turn and sorted into one of the categories in
    CHECK_CATEGORIES. No file is changed or removed. One line is printed
    for every file that is not intact, as it is found, so a long check
    shows progress, and the count of each category is printed at the
    end. The files are loaded one at a time, so memory use is that of
    the largest object.

    Args:
        file_names (list): Names of the compressed files to check.
        load_dir (str, optional): Directory that holds the files.
            DEFAULT_LOAD_DIR is used when it is None.
    Returns:
        dict: The file names of each category, keyed by category name.
            Every category is present, with an empty list if no file
            fell into it.
    Raises:
        TypeError: If file_names is one string instead of a list of names.
    """
    if isinstance(file_names, str):
        raise TypeError(f"file_names must be a list of names, not the single string {file_names!r}")
    directory = _resolve_directory(load_dir, DEFAULT_LOAD_DIR)
    results = {category: [] for category in CHECK_CATEGORIES}
    for file_name in file_names:
        category, reason = _classify_file(directory / file_name)
        results[category].append(file_name)
        if category != "intact":
            print(f"{category}: {file_name}: {reason}")
    for category in CHECK_CATEGORIES:
        print(f"{category}: {len(results[category])}")
    return results
