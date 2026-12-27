"""Trackers, peers, opening files, ratio limits, statistics and columns."""
import ipaddress
import json
import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QInputDialog, QMenu, QMessageBox

from .main_window import COLUMNS, size

SAFE_TO_OPEN = (".mp4", ".mkv", ".webm", ".avi", ".mov", ".mp3", ".flac", ".ogg", ".wav", ".m4a",
                ".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt", ".srt", ".epub")


def edit_trackers(w, key):
    current = "\n".join(url for url, _ in w.client.trackers(key))
    text, ok = QInputDialog.getMultiLineText(w, "Trackers", "One address per line:", current)
    if ok:
        w.client.set_trackers(key, text.split())


def add_peer(w, key):
    text, ok = QInputDialog.getText(w, "Add peer", "Address as IP:port")
    if ok and text.strip():
        host, _, port = text.strip().rpartition(":")
        w.client.add_peer(key, str(ipaddress.ip_address(host.strip("[]"))), int(port))


def open_file(w, key, row):
    path = w.client.file_path(key, row)
    if not os.path.exists(path):
        raise ValueError("That file hasn't started downloading.")
    warning = (f"{os.path.basename(path)} could run code on your PC. "
               "Open it only if you trust where it came from. Open it?")
    if not path.lower().endswith(SAFE_TO_OPEN):
        if QMessageBox.question(w, "Open file", warning) != QMessageBox.Yes:
            return
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def ratio_limit(w, key):
    limits = json.loads(w.settings.value("ratios", "{}"))
    value, ok = QInputDialog.getDouble(
        w, "Seed ratio limit", "Pause at ratio (0 = use the global setting):",
        limits.get(key, 0), 0, 1000, 2)
    if ok:
        limits[key] = value
        w.settings.setValue("ratios", json.dumps(limits))


def statistics(w):
    down, up = w.client.totals()
    QMessageBox.information(
        w, "Statistics", f"Torrents: {len(w.client.list_snapshots())}\nDownloaded: {size(down)}\n"
        f"Uploaded: {size(up)}\nShare ratio: {up / max(down, 1):.2f}")


def setup_columns(w):
    """Right-click a column header to show or hide columns."""
    header = w.table.horizontalHeader()
    hidden = set(json.loads(w.settings.value("hidden_columns", "[]")))
    for column in hidden:
        w.table.setColumnHidden(column, True)

    def toggle(column, visible):
        w.table.setColumnHidden(column, not visible)
        hidden.discard(column) if visible else hidden.add(column)
        w.settings.setValue("hidden_columns", json.dumps(sorted(hidden)))

    def menu(pos):
        popup = QMenu(w)
        for column, name in enumerate(COLUMNS[1:], 1):
            action = popup.addAction(name)
            action.setCheckable(True)
            action.setChecked(column not in hidden)
            action.triggered.connect(lambda shown, column=column: toggle(column, shown))
        popup.exec(header.mapToGlobal(pos))

    header.setContextMenuPolicy(Qt.CustomContextMenu)
    header.customContextMenuRequested.connect(menu)


def rename_file(w, key, row):
    old = os.path.basename(w.client.files(key)[row][0])
    name, ok = QInputDialog.getText(w, "Rename file", "New name:", text=old)
    if ok and name.strip() != old:
        w.client.rename_file(key, row, name.strip())
        w.show_files()
