import os
import sys

from PySide6.QtCore import QItemSelectionModel, QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHeaderView, QInputDialog, QLabel,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QSplitter, QStyle,
    QStyledItemDelegate, QStyleOptionProgressBar, QTableWidget, QTableWidgetItem, QTabWidget,
)

from engine.client import Client
from engine.session import SessionManager

from . import windows

COLUMNS = ["Name", "Status", "Progress", "Down", "Up", "Seeds", "Peers", "ETA", "Size"]
FILTERS = {
    "All": lambda s: True,
    "Downloading": lambda s: not s.is_paused and s.progress < 1,
    "Seeding": lambda s: s.state == "Seeding",
    "Completed": lambda s: s.progress >= 1,
    "Paused": lambda s: s.is_paused,
}
STYLE = """
QToolBar { spacing: 6px; padding: 6px; }
QToolButton { padding: 6px 10px; }
QListWidget#sidebar { border: none; background: palette(alternate-base); }
QListWidget#sidebar::item { padding: 9px; }
QListWidget#sidebar::item:selected { background: palette(highlight); color: palette(highlighted-text); }
QHeaderView::section { border: none; padding: 6px; }
"""


def size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def eta(s):
    if s.progress >= 1 or s.download_rate <= 0:
        return "—"
    minutes, seconds = divmod(int((s.total_size - s.downloaded) / s.download_rate), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m {seconds}s"


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        value = index.data(Qt.UserRole) or 0.0
        bar = QStyleOptionProgressBar()
        bar.rect = option.rect.adjusted(4, 5, -4, -5)
        bar.palette = option.palette
        bar.state = QStyle.State_Enabled | QStyle.State_Horizontal
        bar.minimum, bar.maximum, bar.progress = 0, 1000, int(value * 1000)
        bar.text, bar.textVisible = f"{value:.1%}", True
        bar.textAlignment = Qt.AlignCenter
        QApplication.style().drawControl(QStyle.CE_ProgressBar, bar, painter)


class MainWindow(QMainWindow):
    def __init__(self, client):
        super().__init__()
        self.client, self.keys = client, []
        self.settings = QSettings("Piecewise", "Piecewise")
        self.setWindowTitle("Piecewise")
        self.resize(1100, 650)

        toolbar = self.addToolBar("Main")
        toolbar.setMovable(False)
        for text, action in [
            ("＋ Add torrent", self.add_files), ("🔗 Add magnet", self.add_magnet),
            ("▶ Start", lambda: self.control(client.resume)),
            ("⏸ Pause", lambda: self.control(client.pause)),
            ("✕ Remove", self.remove), ("📂 Open folder", self.open_folder),
            ("⚙ Speed limits", self.edit_limits),
        ]:
            toolbar.addAction(text).triggered.connect(action)

        self.sidebar = QListWidget(objectName="sidebar")
        self.sidebar.addItems(list(FILTERS))
        self.sidebar.setCurrentRow(0)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setItemDelegateForColumn(2, ProgressDelegate(self.table))

        self.general = QLabel(margin=10, alignment=Qt.AlignTop | Qt.AlignLeft)
        self.general.setTextFormat(Qt.PlainText)  # torrent names are untrusted
        self.general.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.file_list = QListWidget()
        tabs = QTabWidget()
        tabs.addTab(self.general, "General")
        tabs.addTab(self.file_list, "Files")

        right = QSplitter(Qt.Vertical)
        right.addWidget(self.table)
        right.addWidget(tabs)
        right.setSizes([420, 200])
        main = QSplitter()
        main.addWidget(self.sidebar)
        main.addWidget(right)
        main.setSizes([160, 940])
        main.setStretchFactor(1, 1)
        self.setCentralWidget(main)

        self.sidebar.currentRowChanged.connect(lambda _: self.refresh())
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.file_list.itemChanged.connect(self.file_toggled)
        self.timer = QTimer(self, interval=1000, timeout=self.refresh)
        self.timer.start()
        QTimer(self, interval=60000, timeout=client.save_all).start()
        self.apply_limits()
        self.refresh()

    def current(self):
        row = self.table.currentRow()
        return self.keys[row] if 0 <= row < len(self.keys) else None

    def selected(self):
        rows = sorted(i.row() for i in self.table.selectionModel().selectedRows())
        # Rows hidden by search or label filters are never acted on.
        return [self.keys[r] for r in rows if r < len(self.keys) and not self.table.isRowHidden(r)]

    def refresh(self):
        selected, chosen, old_keys = self.current(), self.selected(), self.keys
        everything = self.client.list_snapshots()
        for i, (name, match) in enumerate(FILTERS.items()):
            self.sidebar.item(i).setText(f"{name}  ({sum(map(match, everything))})")
        match = list(FILTERS.values())[self.sidebar.currentRow()]
        rows = [s for s in everything if match(s)]

        self.table.blockSignals(True)
        self.keys = [s.info_hash for s in rows]
        self.table.setRowCount(len(rows))
        for r, s in enumerate(rows):
            values = [s.name, "Error" if s.error else s.state, "", size(s.download_rate) + "/s",
                      size(s.upload_rate) + "/s", str(s.num_seeds), str(s.num_peers), eta(s),
                      size(s.total_size)]
            for c, text in enumerate(values):
                item = self.table.item(r, c)
                if item is None:
                    item = QTableWidgetItem()
                    self.table.setItem(r, c, item)
                item.setText(text)
            self.table.item(r, 2).setData(Qt.UserRole, s.progress)
        if self.keys != old_keys:  # rows moved, so reselect the same torrents
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)
            if selected in self.keys:
                self.table.setCurrentCell(self.keys.index(selected), 0, QItemSelectionModel.NoUpdate)
            for key in chosen:
                if key in self.keys:
                    self.table.selectionModel().select(
                        self.table.model().index(self.keys.index(key), 0),
                        QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self.table.blockSignals(False)

        if self.current() != selected or (selected and not self.file_list.count()):
            self.show_files()
        self.show_general(rows)
        down = sum(s.download_rate for s in everything)
        up = sum(s.upload_rate for s in everything)
        self.statusBar().showMessage(f"↓ {size(down)}/s    ↑ {size(up)}/s")
        if self.client.messages:
            QMessageBox.warning(self, "Piecewise", self.client.messages.pop(0))

    def show_general(self, rows):
        key = self.current()
        s = next((s for s in rows if s.info_hash == key), None)
        self.general.setText("Select a torrent to see its details." if s is None else (
            f"{s.name}\n\nSaved to: {s.save_path}\nInfo hash: {s.info_hash}\n"
            f"Downloaded: {size(s.downloaded)} of {size(s.total_size)}\n{s.error}"))

    def selection_changed(self):
        self.show_files()
        self.show_general(self.client.list_snapshots())

    def show_files(self):
        key = self.current()
        self.file_list.blockSignals(True)
        self.file_list.clear()
        for path, length, wanted in (self.client.files(key) if key else []):
            item = QListWidgetItem(f"{path}   ({size(length)})", self.file_list)
            item.setCheckState(Qt.Checked if wanted else Qt.Unchecked)
        self.file_list.blockSignals(False)

    def file_toggled(self, item):
        if self.current():
            self.client.set_file(self.current(), self.file_list.row(item),
                                 item.checkState() == Qt.Checked)

    def attempt(self, action, *args):
        try:
            action(*args)
        except Exception as exc:  # show the problem instead of crashing
            QMessageBox.warning(self, "Piecewise", str(exc))
        self.refresh()

    def control(self, action):
        if self.current():
            self.attempt(action, self.current())

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Open torrent", "", "Torrent files (*.torrent)")
        for path in paths:
            self.attempt(self.client.add_torrent_file, path)

    def add_magnet(self):
        uri, ok = QInputDialog.getText(self, "Add magnet", "Magnet link:")
        if ok and uri.strip():
            self.attempt(self.client.add_magnet, uri, True)

    def remove(self):
        key = self.current()
        if key and QMessageBox.question(
                self, "Remove torrent",
                "Remove from the list? Downloaded files are kept.") == QMessageBox.Yes:
            self.attempt(self.client.remove, key)

    def open_folder(self):
        key = self.current()
        path = self.client.get_snapshot(key).save_path if key else self.client.default_save_path
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def edit_limits(self):
        for name, label in (("down", "Download"), ("up", "Upload")):
            value, ok = QInputDialog.getInt(
                self, "Speed limits", f"{label} limit in KB/s (0 = unlimited):",
                int(self.settings.value(name, 0)), 0, 1_000_000)
            if ok:
                self.settings.setValue(name, value)
        self.apply_limits()

    def apply_limits(self):
        self.client.set_limits(int(self.settings.value("down", 0)), int(self.settings.value("up", 0)))

    def closeEvent(self, event):
        self.timer.stop()
        self.client.save_all(wait=True)
        self.client.sm.shutdown()
        event.accept()


def run(window_class=MainWindow):
    app = QApplication(sys.argv)
    app.setApplicationName("Piecewise")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    items = [a if a.startswith("magnet:") else os.path.abspath(a) for a in sys.argv[1:]]
    if windows.forward(items):
        return 0
    data = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    downloads = os.path.join(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation), "Piecewise")
    session = SessionManager()
    if QSettings("Piecewise", "Piecewise").value("proxy", ""):
        session.session.pause()  # stay offline until the proxy is applied
    client = Client(session, downloads, os.path.join(data, "state"))
    session.start()
    window = window_class(client)
    window.show()
    windows.listen(window)
    window.open_items(items)
    return app.exec()
