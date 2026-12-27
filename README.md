# Piecewise

**Desktop app (Stage 2):** `python app.py`. It adds a GUI, magnet links, pause/resume/remove,
file selection, speed limits and state saved across restarts. The notes below describe the
Stage 1 CLI, which still works.

A desktop BitTorrent client, built in stages. This drop is **Stage 1**:
a command-line program that loads a `.torrent` file, prints its
metadata, and downloads it for real (real peers, real trackers).

## What Stage 1 does

- Parses a `.torrent` file and prints name, size, file count, piece
  layout, info hash, and trackers.
- Starts an actual BitTorrent download using libtorrent.
- Shows a live progress line: percentage, state, download/upload
  speed, peer/seed counts.
- Validates the save folder and checks free disk space before
  starting.
- Rejects a torrent that's already been added (duplicate detection).
- Shuts down cleanly on Ctrl+C.

## What isn't here yet

Magnet links, the GUI, pause/resume/remove controls, bandwidth
limits, a DHT/tracker/peers view, resuming across app restarts, and
per-file selection are coming in later stages. The engine already
talks to libtorrent's DHT, tracker, and peer-exchange machinery under
the hood (that's what "download" means) — those just aren't
surfaced anywhere in this CLI yet.

## Requirements

- Python 3.10+
- An internet connection

## Install

```bash
cd piecewise
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

`pip install libtorrent` now ships prebuilt wheels for recent Python
versions on Windows/macOS/Linux, so this should just work. If your
platform/Python version doesn't have a wheel yet, install via conda
instead:

```bash
conda install -c conda-forge libtorrent
```

## Run

```bash
python main.py path/to/file.torrent [save_directory]
```

`save_directory` defaults to `./downloads`.

### Getting a legal test torrent

Any officially published Linux distribution torrent works well for
testing — e.g. Ubuntu publishes official `.torrent` files for its
releases at releases.ubuntu.com. Real tracker, real swarm, fully
legal.

## Project layout so far

```
piecewise/
├── main.py                  Stage 1 CLI entry point
├── engine/
│   ├── session.py           libtorrent session lifecycle + alert pump
│   ├── torrent_manager.py   add / list / pause / resume / remove torrents
│   ├── storage.py           save-path validation, disk space, path-traversal defense
│   └── events.py            engine event bus (no Qt / UI dependency)
└── requirements.txt
```

## A note on the libtorrent API

This targets libtorrent 2.1.x's Python bindings. A couple of call
sites (`_STATE_NAMES` in `torrent_manager.py`, `_all_alert_categories`
in `session.py`) use `getattr(..., default)` defensively because a
few enum/attribute names have shifted between libtorrent releases. If
you hit an `AttributeError` on your installed version, that's the
first place to look — `python -c "import libtorrent; print(libtorrent.version)"`
is a good sanity check of what you actually have installed.
