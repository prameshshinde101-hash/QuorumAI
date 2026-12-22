"""Read-only integrity checks against an independently trusted SHA-256 manifest.

Files are opened relative to a pinned POSIX directory descriptor. No checkpoint
is deserialized. A digest match does not establish that a model can resume.
"""

import errno
import hashlib
import os
import re
import stat
import sys
from contextlib import contextmanager
from pathlib import Path


_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_CHUNK = 1024 * 1024

# Availability depends on the build of Python as well as the operating system.
# Recording a failed integrity check on an unsupported host would be misleading.
SUPPORTED = (
    os.name == "posix"
    and all(hasattr(os, name) for name in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK"))
    and {os.open, os.stat} <= os.supports_dir_fd
    and os.stat in os.supports_follow_symlinks
)


@contextmanager
def _directory(path):
    """Open every component without following links, including the last one."""
    anchor = path.anchor or "."
    parts = path.parts[1:] if path.anchor else path.parts
    if ".." in parts or any("\0" in p for p in parts):
        raise OSError(errno.EINVAL, "Unsafe directory")
    # macOS hands out /var/... temporary directories. Address their fixed
    # physical location directly instead of traversing the system links.
    if sys.platform == "darwin" and anchor == "/" and parts[:1] in (("var",), ("tmp",)):
        parts = ("private", *parts)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(anchor, flags)
    try:
        for part in parts:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _error(exc):
    if exc.errno == errno.ENOENT:
        return "missing"
    if exc.errno in (errno.ELOOP, errno.ENOTDIR, errno.EISDIR, errno.EINVAL):
        return "unsafe"
    return "unreadable"


def _version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _check(fd, name, expected):
    try:
        initial = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(initial.st_mode):
            return "unsafe"
        # O_NONBLOCK also guards against replacement with a FIFO between
        # the metadata check and open. Check the actual opened object again.
        handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            opened = os.fstat(handle)
            if not stat.S_ISREG(opened.st_mode):
                return "unsafe"
            if _version(opened) != _version(initial):
                return "changed"
            digest = hashlib.sha256()
            remaining = opened.st_size
            while remaining:
                block = os.read(handle, min(remaining, _CHUNK))
                if not block:
                    return "changed"
                digest.update(block)
                remaining -= len(block)
            if os.read(handle, 1) or _version(os.fstat(handle)) != _version(opened):
                return "changed"
            try:
                current = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                return "changed"
            if _version(current) != _version(opened):
                return "changed"
            return "match" if digest.hexdigest() == expected else "mismatch"
        finally:
            os.close(handle)
    except OSError as exc:
        return _error(exc)


def check_files(directory: Path, manifest: dict) -> dict:
    """Check listed regular files in order. Validate all entries before opening.

    Directory symlinks and parent traversal are refused. Unsupported platforms
    fail closed rather than falling back to path-based file access. Checks are
    per-file observations, not an atomic snapshot of a mutable directory.
    """
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("Expected a nonempty filename to SHA-256 mapping")
    entries = list(manifest.items())
    for name, digest in entries:
        if not isinstance(name, str) or not _NAME.fullmatch(name) or ".." in name:
            raise ValueError("Use plain ASCII filenames without leading dots or '..'")
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise ValueError("Use 64 lowercase hexadecimal characters for each SHA-256")
    if not SUPPORTED:
        return {
            "ok": False,
            "error": "File verification requires POSIX directory descriptors and no-follow support.",
            "files": [{"name": name, "status": "unsafe"} for name, _ in entries],
        }
    try:
        with _directory(Path(directory)) as fd:
            statuses = [_check(fd, name, expected) for name, expected in entries]
    except OSError as exc:
        statuses = [_error(exc)] * len(entries)
    return {
        "ok": all(s == "match" for s in statuses),
        "files": [{"name": name, "status": status} for (name, _), status in zip(entries, statuses)],
    }
