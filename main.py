#!/usr/bin/env python3
"""Piecewise — Stage 1 CLI.

Loads a .torrent file, prints its metadata, and downloads it, printing
live progress until it finishes or you press Ctrl+C.

Usage:
    python main.py path/to/file.torrent [save_directory]
"""
import argparse
import signal
import sys
import time

from engine.session import SessionManager
from engine.storage import StorageError
from engine.torrent_manager import (
    DuplicateTorrentError,
    TorrentManager,
    load_torrent_info,
)


def format_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024:
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} PB"


def print_metadata(info) -> None:
    print(f"Name:        {info.name()}")
    print(f"Size:        {format_size(info.total_size())}")
    print(f"Files:       {info.num_files()}")
    print(f"Piece size:  {format_size(info.piece_length())}  ({info.num_pieces()} pieces)")
    print(f"Info hash:   {info.info_hash()}")
    trackers = info.trackers()
    print(f"Trackers:    {len(trackers)}")
    for t in trackers[:5]:
        print(f"  - {t.url}")
    if len(trackers) > 5:
        print(f"  ... and {len(trackers) - 5} more")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Piecewise (Stage 1 CLI)")
    parser.add_argument("torrent_file", help="Path to a .torrent file")
    parser.add_argument(
        "save_dir", nargs="?", default="./downloads",
        help="Where to save the download (default: ./downloads)",
    )
    args = parser.parse_args()

    try:
        info = load_torrent_info(args.torrent_file)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Couldn't read '{args.torrent_file}': {exc}", file=sys.stderr)
        return 1

    print_metadata(info)

    session_mgr = SessionManager()
    session_mgr.start()
    try:
        manager = TorrentManager(session_mgr, args.save_dir)
    except StorageError as exc:
        print(f"Couldn't prepare download folder: {exc}", file=sys.stderr)
        session_mgr.shutdown()
        return 1

    stop_requested = False

    def handle_sigint(signum, frame):
        nonlocal stop_requested
        stop_requested = True
        print("\nShutting down...")

    signal.signal(signal.SIGINT, handle_sigint)

    try:
        info_hash = manager.add_torrent_file(args.torrent_file)
    except (DuplicateTorrentError, StorageError, ValueError) as exc:
        print(f"Couldn't add torrent: {exc}", file=sys.stderr)
        session_mgr.shutdown()
        return 1

    print(f"Downloading to: {manager.default_save_path}")
    print("Press Ctrl+C to stop.\n")

    try:
        while not stop_requested:
            snap = manager.get_snapshot(info_hash)
            bar_width = 30
            filled = int(bar_width * snap.progress)
            bar = "#" * filled + "-" * (bar_width - filled)
            print(
                f"\r[{bar}] {snap.progress * 100:5.1f}%  "
                f"{snap.state:<20} "
                f"down {format_size(snap.download_rate)}/s  "
                f"up {format_size(snap.upload_rate)}/s  "
                f"peers {snap.num_peers}  seeds {snap.num_seeds}   ",
                end="", flush=True,
            )
            if snap.state in ("Seeding", "Finished"):
                print("\n\nDownload complete.")
                break
            if snap.error:
                print(f"\n\nTorrent error: {snap.error}")
                break
            time.sleep(1)
    finally:
        session_mgr.shutdown()

    return 0


if __name__ == "__main__":
    sys.exit(main())
