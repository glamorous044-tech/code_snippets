"""Store Python objects as xz-compressed pickle files.

The xz command-line tool does the compression. Python streams the pickle
through a pipe, so no uncompressed copy is written to disk or held in
memory. POSIX only.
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
DEFAULT_PICKLE_PATH: str = "object.pkl.xz"

XzProcess = subprocess.Popen


class XzCommandError(RuntimeError):
    """The xz command exited with an error while writing or reading a file."""


def _resolve_path(path: Optional[str]) -> Path:
    """Return the given path, or the default path when none is given.

    The default is looked up on every call and is not bound in the
    public signatures, so a change to DEFAULT_PICKLE_PATH after import
    takes effect.

    Args:
        path: Path given by the caller, or None.
    Returns:
        The path to use.
    """
    return Path(DEFAULT_PICKLE_PATH if path is None else path)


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


def write_compressed_pickle(obj: object, target_path: Optional[str] = None) -> None:
    """Pickle an object and store it as an xz-compressed file.

    The pickle is streamed into xz, and xz writes to a uniquely named
    temporary file beside the target. The call returns only after xz has
    exited. The temporary file is renamed onto the target only if xz
    succeeded, and the rename is atomic, so a reader sees either the
    previous file or the complete new one and never a partial file. The
    temporary file is in the target's directory because a rename is only
    atomic within one filesystem. Its unique name keeps simultaneous
    writers from colliding. On any failure the temporary file is removed
    and an existing target is left untouched.

    Args:
        obj: Object to store. It must be picklable.
        target_path: Path of the compressed file to create or replace.
            DEFAULT_PICKLE_PATH is used when it is None.
    Raises:
        XzCommandError: If xz exits with an error.
    """
    resolved_path = _resolve_path(target_path)
    temp_path = resolved_path.with_name(f".{resolved_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(temp_path, "wb") as temp_file, tempfile.TemporaryFile() as error_file:
            pipe = subprocess.PIPE
            xz_process = subprocess.Popen(XZ_COMPRESS_COMMAND, stdin=pipe, stdout=temp_file, stderr=error_file)
            _send_pickle_to_xz(obj, xz_process)
            _raise_if_xz_failed(xz_process, error_file, resolved_path, cause=None)
        os.replace(temp_path, resolved_path)
    finally:
        temp_path.unlink(missing_ok=True)


def read_compressed_pickle(source_path: Optional[str] = None) -> object:
    """Load an object from an xz-compressed pickle file.

    xz decompresses to a pipe and the object is unpickled from that pipe
    as the data arrives. The file on disk is never changed, so any number
    of readers can use it at once. When unpickling fails because xz
    failed, for example on a truncated file, the xz error is raised with
    the pickle error as its cause, because the xz message names the real
    problem. Only load files from a trusted source: unpickling can run
    code contained in the file.

    Args:
        source_path: Path of the compressed file to read.
            DEFAULT_PICKLE_PATH is used when it is None.
    Returns:
        The stored object.
    Raises:
        XzCommandError: If xz exits with an error.
        pickle.UnpicklingError: If the decompressed data is not exactly one pickled object.
        EOFError: If the decompressed data is empty.
    """
    resolved_path = _resolve_path(source_path)
    command = XZ_DECOMPRESS_COMMAND + [str(resolved_path)]
    with tempfile.TemporaryFile() as error_file:
        xz_process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=error_file)
        try:
            obj = _receive_pickle_from_xz(xz_process)
        except (EOFError, pickle.UnpicklingError) as error:
            _raise_if_xz_failed(xz_process, error_file, resolved_path, cause=error)
            raise
        _raise_if_xz_failed(xz_process, error_file, resolved_path, cause=None)
    return obj
