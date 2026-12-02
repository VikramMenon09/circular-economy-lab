"""Bounded reads and new-only atomic report publication."""

import os
from pathlib import Path
import stat
import tempfile

from .inputs import InputError, MAX_INPUT_BYTES


def read_bounded(path: Path, maximum_bytes: int) -> bytes:
    """Read one regular-file snapshot under a caller-selected positive byte cap."""
    if type(maximum_bytes) is not int or maximum_bytes < 1:
        raise ValueError("The read limit must be a positive integer")
    # Nonblocking open avoids waiting on a FIFO on platforms that support it.
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(descriptor, "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode):
            raise InputError("Input must be a regular file")
        if metadata.st_size > maximum_bytes:
            raise InputError(f"Input exceeds {maximum_bytes} bytes")
        raw = stream.read(maximum_bytes + 1)
    if len(raw) > maximum_bytes:
        raise InputError(f"Input exceeds {maximum_bytes} bytes")
    return raw


def read_input(path: Path) -> bytes:
    """Keep scenario and grid inputs under their existing 64 KiB limit."""
    return read_bounded(path, MAX_INPUT_BYTES)


def publish_new(path: Path, payload: bytes) -> None:
    """Publish a complete file, never replacing any existing file or symlink.

    Staging happens on the target filesystem. An exclusive hard link is the
    commit operation; unsupported filesystems fail without a copy fallback.
    """
    if os.path.lexists(path):
        raise FileExistsError(
            f"Output already exists (including source aliases): {path}"
        )
    descriptor, temporary = tempfile.mkstemp(
        prefix=".circular-economy-", suffix=".tmp", dir=path.parent
    )
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
