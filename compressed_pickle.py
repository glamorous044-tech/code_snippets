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
import tempfile
import uuid
from pathlib import Path
from typing import IO, List, Optional, Tuple

XZ_COMPRESS_COMMAND: List[str] = ["xz", "--compress", "--stdout", "--threads=0"]
XZ_DECOMPRESS_COMMAND: List[str] = ["xz", "--decompress", "--stdout"]
XZ_ACCEPTED_EXIT_STATUSES: Tuple[int, int] = (0, -signal.SIGPIPE)
DEFAULT_DIRECTORY_PATH: str = "."

XzProcess = subprocess.Popen


class XzCommandError(RuntimeError):
    """The xz command exited with an error while writing or reading a file."""


def _resolve_directory(directory_path: Optional[str]) -> Path:
    """Return the given directory, or the default directory when none is given.

    The default is looked up on every call and is not bound in the
    public signatures, so a change to DEFAULT_DIRECTORY_PATH after import
    takes effect.

    Args:
        directory_path: Directory given by the caller, or None.
    Returns:
        The directory to use.
    """
    return Path(DEFAULT_DIRECTORY_PATH if directory_path is None else directory_path)


def _get_file_name(obj: object) -> str:
    """Return the file name of an object, taken from its filename attribute.

    An object without a usable filename is rejected rather than given a
    made-up name, because objects saved under a shared fallback name
    would overwrite each other silently.

    Args:
        obj: Object to name a file for.
    Returns:
        The file name, exactly as the attribute gives it.
    Raises:
        ValueError: If the attribute is missing, is not a string or is empty.
    """
    file_name = getattr(obj, "filename", None)
    if not isinstance(file_name, str) or not file_name:
        raise ValueError(f"Cannot name a file for a {type(obj).__name__} object: its filename is {file_name!r}")
    return file_name


def _raise_if_xz_failed(xz_process: XzProcess, error_file: IO[bytes], path: Path, cause: Optional[Exception]) -> None:
    """Raise XzCommandError with xz's own message when xz exited with an error.

    A status of minus SIGPIPE is accepted along with zero. It means xz was
    stopped because the reader closed the pipe after a pickle error, so
    the pickle error is the real cause and must not be masked.

    Args:
        xz_process: Finished xz process.
        error_file: File that received xz's standard error.
        path: File xz was writing or reading, named in the message.
        cause: Earlier exception that the xz failure explains, or None.
    Raises:
        XzCommandError: If xz exited with any other status.
    """
    if xz_process.returncode in XZ_ACCEPTED_EXIT_STATUSES:
        return
    error_file.seek(0)
    error_text = error_file.read().decode(errors="replace").strip()
    raise XzCommandError(f"xz exited with status {xz_process.returncode} for {path}: {error_text}") from cause


def _send_pickle_to_xz(obj: object, xz_process: XzProcess) -> None:
    """Stream the pickle of an object into a running xz process and wait for xz to exit.

    BrokenPipeError is suppressed because it only means xz exited before
    reading everything. The caller then reports xz's exit status and
    message, which name the real cause. The pipe is closed and xz is
    awaited even when pickling fails, so no xz process is left running.

    Args:
        obj: Object to pickle.
        xz_process: Running xz process whose standard input is a pipe.
    """
    try:
        with contextlib.suppress(BrokenPipeError):
            pickle.dump(obj, xz_process.stdin, protocol=pickle.HIGHEST_PROTOCOL)
    finally:
        with contextlib.suppress(BrokenPipeError):
            xz_process.stdin.close()
        xz_process.wait()


def _receive_pickle_from_xz(xz_process: XzProcess) -> object:
    """Load one pickled object from a running xz process and wait for xz to exit.

    After the object is loaded, the output is read once more to confirm
    it has ended. This makes the pickle the whole content of the file:
    silently ignoring extra data would drop whatever it holds. It also
    means xz has finished writing before the pipe is closed, so its exit
    status reflects the file and not the closed pipe.

    Args:
        xz_process: Running xz process whose standard output is a pipe.
    Returns:
        The unpickled object.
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


def save_compressed_pickle(obj: object, directory_path: Optional[str] = None) -> None:
    """Pickle an object and save it as an xz-compressed file named by the object.

    The file name is the object's filename attribute and the file is
    placed in the directory. The pickle is streamed into xz, and xz
    writes to a uniquely named temporary file beside the target. The call
    returns only after xz has exited. The temporary file is renamed onto
    the target only if xz succeeded, and the rename is atomic, so a
    reader sees either the previous file or the complete new one and
    never a partial file. The temporary file is in the target's directory
    because a rename is only atomic within one filesystem. Its unique
    name keeps simultaneous writers from colliding. On any failure the
    temporary file is removed and an existing target is left untouched.

    Args:
        obj: Object to save. It must be picklable and have a filename attribute.
        directory_path: Directory to save into. DEFAULT_DIRECTORY_PATH is
            used when it is None.
    Raises:
        ValueError: If the object has no usable filename attribute.
        XzCommandError: If xz exits with an error.
    """
    target_path = _resolve_directory(directory_path) / _get_file_name(obj)
    temp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temp_path, "wb") as temp_file, tempfile.TemporaryFile() as error_file:
            pipe = subprocess.PIPE
            xz_process = subprocess.Popen(XZ_COMPRESS_COMMAND, stdin=pipe, stdout=temp_file, stderr=error_file)
            _send_pickle_to_xz(obj, xz_process)
            _raise_if_xz_failed(xz_process, error_file, target_path, cause=None)
        os.replace(temp_path, target_path)
    finally:
        temp_path.unlink(missing_ok=True)


def load_compressed_pickle(file_name: str, directory_path: Optional[str] = None) -> object:
    """Load an object from an xz-compressed pickle file in a directory.

    xz decompresses to a pipe and the object is unpickled from that pipe
    as the data arrives. The file on disk is never changed, so any number
    of readers can use it at once. When unpickling fails because xz
    failed, for example on a truncated file, the xz error is raised with
    the pickle error as its cause, because the xz message names the real
    problem. Only load files from a trusted source: unpickling can run
    code contained in the file.

    Args:
        file_name: Name of the compressed file, as in the object's filename attribute.
        directory_path: Directory that holds the file.
            DEFAULT_DIRECTORY_PATH is used when it is None.
    Returns:
        The stored object.
    Raises:
        XzCommandError: If xz exits with an error.
        pickle.UnpicklingError: If the decompressed data is not exactly one pickled object.
        EOFError: If the decompressed data is empty.
    """
    source_path = _resolve_directory(directory_path) / file_name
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
