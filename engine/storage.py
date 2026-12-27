"""Save-path validation and disk-space checks.

This module is the app's defense against two classes of problems:
  1. Malformed or hostile torrent metadata trying to write outside
     the intended download directory (path traversal).
  2. Starting a download that will obviously run out of disk space.

`prepare_save_path` is used from Stage 1 onward. `safe_join` becomes
load-bearing once per-file selection lands (a later stage) — it's
written now so both stages share one code path instead of two.
"""
import os
import shutil


class StorageError(Exception):
    pass


def prepare_save_path(save_path: str) -> str:
    """Resolve and validate a torrent's save directory.

    Creates the directory if it doesn't exist and returns its
    absolute, normalized form. Raises StorageError if it can't be
    used.
    """
    abs_path = os.path.abspath(os.path.expanduser(save_path))
    try:
        os.makedirs(abs_path, exist_ok=True)
    except OSError as exc:
        raise StorageError(f"Can't create download folder {abs_path!r}: {exc}") from exc
    if not os.access(abs_path, os.W_OK):
        raise StorageError(f"Download folder {abs_path!r} is not writable")
    return abs_path


def safe_join(root: str, relative_path: str) -> str:
    """Join `relative_path` under `root`, rejecting path traversal.

    libtorrent sanitizes file paths that come from .torrent metadata
    itself, but this is a second, independent check applied any time
    *our own* code builds a filesystem path from data that ultimately
    originated in a .torrent file or magnet metadata handed to us by
    a stranger on the internet. Defense in depth.
    """
    root_abs = os.path.abspath(root)
    candidate = os.path.abspath(os.path.join(root_abs, relative_path))
    if candidate != root_abs and not candidate.startswith(root_abs + os.sep):
        raise StorageError(f"Rejected unsafe path in torrent metadata: {relative_path!r}")
    return candidate


def check_disk_space(save_path: str, required_bytes: int, min_free_bytes: int = 100 * 1024 * 1024) -> None:
    """Raise StorageError if there isn't enough free space.

    `min_free_bytes` is a safety cushion left over after the download
    so the disk doesn't fill completely.
    """
    usage = shutil.disk_usage(save_path)
    if usage.free < required_bytes + min_free_bytes:
        raise StorageError(
            f"Not enough free disk space: need about {required_bytes / 1e9:.2f} GB, "
            f"have {usage.free / 1e9:.2f} GB free at {save_path!r}"
        )
