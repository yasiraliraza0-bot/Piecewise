"""Adds, tracks, and reports on torrents. This is the object the UI
(and, for now, the CLI) talks to — it never touches libtorrent's
session directly.
"""
import os
from dataclasses import dataclass

try:
    import libtorrent as lt
except ImportError as exc:
    raise ImportError(
        "The 'libtorrent' package is required. Install it with "
        "'pip install libtorrent' (see README.md if that doesn't find "
        "a wheel for your platform)."
    ) from exc

from .session import SessionManager
from .storage import prepare_save_path, check_disk_space


@dataclass
class TorrentSnapshot:
    """A UI-friendly, read-only snapshot of one torrent's state. We
    hand these to the UI instead of libtorrent's own status object so
    the UI package never needs to import libtorrent directly.
    """
    info_hash: str
    name: str
    state: str
    progress: float          # 0.0 - 1.0
    download_rate: int       # bytes/sec
    upload_rate: int         # bytes/sec
    num_peers: int
    num_seeds: int
    total_size: int          # bytes, respects file selection
    downloaded: int          # bytes
    save_path: str
    is_paused: bool
    error: str = ""


_STATE_NAMES = {
    getattr(lt.torrent_status, "checking_files", -1): "Checking",
    getattr(lt.torrent_status, "downloading_metadata", -2): "Fetching metadata",
    getattr(lt.torrent_status, "downloading", -3): "Downloading",
    getattr(lt.torrent_status, "finished", -4): "Finished",
    getattr(lt.torrent_status, "seeding", -5): "Seeding",
    getattr(lt.torrent_status, "allocating", -6): "Allocating",
    getattr(lt.torrent_status, "checking_resume_data", -7): "Checking resume data",
}


def _state_name(status) -> str:
    if status.flags & lt.torrent_flags.paused:
        return "Paused"
    return _STATE_NAMES.get(status.state, "Unknown")


class DuplicateTorrentError(Exception):
    pass


def load_torrent_info(torrent_path: str):
    """Parse a .torrent file into an lt.torrent_info, raising normal
    Python exceptions instead of letting libtorrent's raw errors
    (which vary by version) propagate uncaught.
    """
    if not os.path.isfile(torrent_path):
        raise FileNotFoundError(f"No such .torrent file: {torrent_path!r}")
    try:
        return lt.torrent_info(torrent_path)
    except RuntimeError as exc:
        raise ValueError(f"'{torrent_path}' isn't a valid .torrent file: {exc}") from exc


class TorrentManager:
    def __init__(self, session_manager: SessionManager, default_save_path: str):
        self.sm = session_manager
        self.default_save_path = prepare_save_path(default_save_path)
        self._handles: dict[str, lt.torrent_handle] = {}  # info hash (hex) -> handle

    def add_torrent_file(self, torrent_path: str, save_path: str | None = None) -> str:
        """Load a .torrent file and start downloading it. Returns the
        torrent's info hash (hex string) — used everywhere else in
        the app to refer to this torrent.
        """
        info = load_torrent_info(torrent_path)
        info_hash = str(info.info_hash())
        if info_hash in self._handles:
            raise DuplicateTorrentError(f"'{info.name()}' is already added")

        target_dir = prepare_save_path(save_path or self.default_save_path)
        check_disk_space(target_dir, info.total_size())

        params = lt.add_torrent_params()
        params.ti = info
        params.save_path = target_dir

        handle = self.sm.session.add_torrent(params)
        self._handles[info_hash] = handle
        return info_hash

    def pause(self, info_hash: str) -> None:
        self._handles[info_hash].pause()

    def resume(self, info_hash: str) -> None:
        self._handles[info_hash].resume()

    def remove(self, info_hash: str) -> None:
        handle = self._handles.pop(info_hash)
        self.sm.session.remove_torrent(handle)

    def get_snapshot(self, info_hash: str) -> TorrentSnapshot:
        return self._snapshot(info_hash, self._handles[info_hash])

    def list_snapshots(self) -> list[TorrentSnapshot]:
        return [self._snapshot(h, handle) for h, handle in self._handles.items()]

    def _snapshot(self, info_hash: str, handle) -> TorrentSnapshot:
        s = handle.status()
        errc = getattr(s, "errc", None)
        return TorrentSnapshot(
            info_hash=info_hash,
            name=s.name or "(fetching name...)",
            state=_state_name(s),
            progress=s.progress,
            download_rate=s.download_rate,
            upload_rate=s.upload_rate,
            num_peers=s.num_peers,
            num_seeds=s.num_seeds,
            total_size=s.total_wanted,
            downloaded=s.total_wanted_done,
            save_path=s.save_path,
            is_paused=bool(s.flags & lt.torrent_flags.paused),
            error=errc.message() if errc and errc.value() else "",
        )
