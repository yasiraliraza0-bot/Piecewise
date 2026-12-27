"""RSS, scheduler, labels, torrent creator, pieces, priorities, preferences and tray."""
import json
import os
import threading
from datetime import datetime

from PySide6.QtCore import QItemSelectionModel, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QScrollArea,
    QFormLayout, QHeaderView, QInputDialog, QLineEdit, QMenu, QMessageBox, QSpinBox,
    QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from PySide6.QtWidgets import QListWidget, QListWidgetItem, QPushButton

from engine import rss
from engine.storage import StorageError

from . import extras, more
from .main_window import size
from .glass_window import GlassWindow, white

PRIORITIES = {"Skip": 0, "Low": 1, "Normal": 4, "High": 7}
MARKS = ["■", "◧", "□", "▲"]  # full, limited, stopped, seeding only


def app_icon():
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#202020"))
    p.setPen(QPen(white(230), 4))
    p.drawRoundedRect(4, 4, 56, 56, 16, 16)
    for x, y, alpha in ((18, 18, 255), (34, 18, 140), (18, 34, 140), (34, 34, 255)):
        p.fillRect(x, y, 12, 12, white(alpha))
    p.end()
    return QIcon(pixmap)


class PieceMap(QWidget):
    have = []

    def paintEvent(self, _):
        p = QPainter(self)
        total = len(self.have)
        p.setPen(white(170))
        if not total:
            p.drawText(6, 14, "Select a torrent to see its pieces.")
            return
        p.drawText(6, 14, f"{sum(self.have)} of {total} pieces verified")
        cell = 9
        columns = max(1, self.width() // cell)
        blocks = min(total, columns * max(1, (self.height() - 22) // cell))
        for i in range(blocks):
            part = self.have[i * total // blocks:(i + 1) * total // blocks]
            p.fillRect(i % columns * cell, 22 + i // columns * cell, cell - 2, cell - 2,
                       white(30 + 210 * sum(part) // len(part)))


class FullWindow(GlassWindow):
    def __init__(self, client):
        super().__init__(client)
        self.spec = [
            ("folder", "Download folder", client.default_save_path),
            ("port", "Listening port", 6881),
            ("down", "Download limit, KB/s (0 = none)", 0),
            ("up", "Upload limit, KB/s (0 = none)", 0),
            ("max_downloads", "Active downloads", 3),
            ("max_seeds", "Active seeds", 5),
            ("ratio", "Pause seeding at ratio (0 = never)", 0.0),
            ("alt_down", "Scheduled download limit, KB/s", 100),
            ("alt_up", "Scheduled upload limit, KB/s", 50),
            ("dht", "DHT", True), ("lsd", "Local peer discovery", True),
            ("upnp", "UPnP and NAT-PMP", True), ("tray", "Close to tray", False),
            ("rss_feeds", "RSS feeds (space separated)", ""),
            ("rss_filter", "Auto-download titles containing (commas, * = all)", ""),
        ]
        self.spec += extras.SPEC
        self.labels = json.loads(self.settings.value("labels", "{}"))
        self.seen = json.loads(self.settings.value("rss_seen", "[]"))
        self.rss_queue, self.rss_thread = [], None
        self.unfinished, self.asking, self.quitting = set(), set(), False

        self.labels_box = QComboBox()
        self.labels_box.setStyleSheet("padding: 6px 14px; border-radius: 16px;"
                                      "border: 1px solid rgba(255,255,255,65); background: #101010;")
        header = self.search.parentWidget()
        for button in header.findChildren(QToolButton):
            if button.toolTip() == "Speed limits":
                button.setToolTip("Preferences")
        bar = header.layout()
        for glyph, tip, action in (("✦", "Create torrent", self.new_torrent),
                                   ("#", "Set label", self.set_label),
                                   ("◷", "Scheduler", self.edit_schedule),
                                   ("Σ", "Statistics", lambda: more.statistics(self))):
            button = QToolButton(text=glyph, toolTip=tip)
            button.clicked.connect(lambda _=False, run=action: run())
            bar.insertWidget(bar.count() - 2, button)
        bar.insertWidget(bar.count() - 1, self.labels_box)

        self.piece_map = PieceMap()
        self.findChild(QTabWidget).addTab(self.piece_map, "Pieces")
        self.file_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.file_list.customContextMenuRequested.connect(self.file_menu)
        self.file_list.itemDoubleClicked.connect(lambda item: extras.play(self, item))

        QApplication.instance().setWindowIcon(app_icon())
        self.tray = QSystemTrayIcon(app_icon(), self)
        menu = QMenu(self)
        menu.addAction("Show").triggered.connect(self.showNormal)
        menu.addAction("Quit").triggered.connect(self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: reason == QSystemTrayIcon.Trigger and self.showNormal())
        self.tray.show()
        self.sort_state = (None, False)
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().sectionClicked.connect(self.sort_by)
        more.setup_columns(self)

        self.fill_labels()
        self.labels_box.currentIndexChanged.connect(lambda _: self.refresh())
        self.apply_prefs()
        self.timer.timeout.connect(self.tick)
        for interval, slot in ((30_000, self.apply_prefs), (900_000, self.check_rss)):
            timer = QTimer(self)
            timer.timeout.connect(slot)
            timer.start(interval)
        QTimer.singleShot(5000, self.check_rss)

    # Preferences and scheduler
    def prefs(self):
        return {key: self.settings.value(key, default, type=type(default))
                for key, _, default in self.spec}

    def apply_prefs(self):
        p = self.prefs()
        extras.apply(self, p)  # proxy first, before anything resumes
        try:
            self.client.configure(p)
        except StorageError as exc:
            self.client.notices.append(str(exc))
        now = datetime.now()
        mode = self.settings.value("schedule", "0" * 168)[now.weekday() * 24 + now.hour]
        limits = (p["alt_down"], p["alt_up"]) if mode == "1" else (p["down"], p["up"])
        self.client.set_limits(*limits)
        self.client.stop_all(mode == "2")
        if mode == "3":
            self.client.block_downloads()

    def edit_limits(self):  # the gear button
        dialog = QDialog(self)
        dialog.setWindowTitle("Preferences")
        outer, area, page = QVBoxLayout(dialog), QScrollArea(), QWidget()
        area.setWidgetResizable(True)
        outer.addWidget(area)
        form = QFormLayout(page)
        values, fields = self.prefs(), {}
        for key, label, default in self.spec:
            if isinstance(default, bool):
                field = QCheckBox()
                field.setChecked(values[key])
            elif isinstance(default, str):
                field = QLineEdit(values[key])
                field.setMinimumWidth(320)
            else:
                field = QDoubleSpinBox() if isinstance(default, float) else QSpinBox()
                field.setMaximum(65535 if "port" in key else 1_000_000)
                field.setValue(values[key])
            form.addRow(label, field)
            fields[key] = field
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        outer.addWidget(buttons)
        area.setWidget(page)
        dialog.resize(780, 560)
        if not dialog.exec():
            return
        for key, field in fields.items():
            if isinstance(field, QCheckBox):
                self.settings.setValue(key, field.isChecked())
            elif isinstance(field, QLineEdit):
                self.settings.setValue(key, field.text())
            else:
                self.settings.setValue(key, field.value())
        self.apply_prefs()
        self.check_rss()

    def edit_schedule(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Click a cell: ■ full speed, ◧ limited, □ stopped, ▲ seeding only")
        grid = list(self.settings.value("schedule", "0" * 168))
        table = QTableWidget(7, 24)
        table.setHorizontalHeaderLabels([str(hour) for hour in range(24)])
        table.setVerticalHeaderLabels(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
        table.setSelectionMode(QTableWidget.NoSelection)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i, mode in enumerate(grid):
            table.setItem(i // 24, i % 24, QTableWidgetItem(MARKS[int(mode)]))

        def cycle(row, column):
            i = row * 24 + column
            grid[i] = str((int(grid[i]) + 1) % 4)
            table.item(row, column).setText(MARKS[int(grid[i])])

        table.cellClicked.connect(cycle)
        QVBoxLayout(dialog).addWidget(table)
        dialog.resize(820, 340)
        dialog.exec()
        self.settings.setValue("schedule", "".join(grid))
        self.apply_prefs()

    # Labels
    def fill_labels(self):
        chosen = self.labels_box.currentText()
        self.labels_box.blockSignals(True)
        self.labels_box.clear()
        self.labels_box.addItems(["All labels"] + sorted(set(self.labels.values())))
        self.labels_box.setCurrentText(chosen)
        self.labels_box.blockSignals(False)
        self.refresh()

    def set_label(self):
        key = self.current()
        if not key:
            return
        choices = [self.labels.get(key, "")] + sorted(set(self.labels.values()))
        label, ok = QInputDialog.getItem(self, "Label", "Label (empty removes it):", choices, 0, True)
        if ok:
            self.labels.pop(key, None)
            if label.strip():
                self.labels[key] = label.strip()
            self.settings.setValue("labels", json.dumps(self.labels))
            self.fill_labels()

    # Creator, file priorities
    def new_torrent(self):
        box = QMessageBox(QMessageBox.Question, "Create torrent", "What do you want to share?", parent=self)
        one_file = box.addButton("A file", QMessageBox.AcceptRole)
        folder = box.addButton("A folder", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() == one_file:
            source = QFileDialog.getOpenFileName(self, "Choose a file")[0]
        elif box.clickedButton() == folder:
            source = QFileDialog.getExistingDirectory(self, "Choose a folder")
        else:
            return
        if not source:
            return
        trackers, ok = QInputDialog.getMultiLineText(self, "Trackers", "One URL per line (optional):")
        if not ok:
            return
        out = QFileDialog.getSaveFileName(self, "Save torrent", source + ".torrent", "Torrent files (*.torrent)")[0]
        if out:
            threading.Thread(target=self.client.create, args=(source, trackers.split(), out),
                             daemon=True).start()

    def show_files(self):
        super().show_files()
        key = self.current()
        if not key or not self.file_list.count():
            return
        names = {level: name for name, level in PRIORITIES.items()}
        self.file_list.blockSignals(True)
        for row, level in enumerate(self.client.priorities(key)[:self.file_list.count()]):
            if level != 4:
                item = self.file_list.item(row)
                item.setText(f"{item.text()}  [{names.get(level, level)}]")
        self.file_list.blockSignals(False)

    def file_menu(self, pos):
        key, row = self.current(), self.file_list.indexAt(pos).row()
        if not key or row < 0:
            return
        menu = QMenu(self)
        for name, level in PRIORITIES.items():
            menu.addAction(name).triggered.connect(
                lambda _=False, level=level: self.set_priority(key, row, level))
        menu.addSeparator()
        menu.addAction("Open").triggered.connect(lambda: self.attempt(more.open_file, self, key, row))
        menu.addAction("Rename…").triggered.connect(lambda: self.attempt(more.rename_file, self, key, row))
        menu.exec(self.file_list.viewport().mapToGlobal(pos))

    def set_priority(self, key, row, level):
        self.client.set_priority(key, row, level)
        QTimer.singleShot(300, self.show_files)  # libtorrent applies it asynchronously

    # Display and background work
    def refresh(self):
        super().refresh()
        if not hasattr(self, "tray"):
            return
        wanted = self.labels_box.currentText()
        for row, key in enumerate(self.keys):
            label = self.labels.get(key)
            if label:
                item = self.table.item(row, 0)
                item.setText(f"{item.text()}  [{label}]")
            if wanted != "All labels" and label != wanted:
                self.table.setRowHidden(row, True)
        key = self.current()
        self.piece_map.have = self.client.pieces(key) if key else []
        self.piece_map.update()

    def check_rss(self):
        p = self.prefs()
        feeds = p["rss_feeds"].split()
        words = [w.strip().lower() for w in p["rss_filter"].split(",") if w.strip()]
        busy = self.rss_thread and self.rss_thread.is_alive()
        if feeds and not busy:
            self.rss_thread = threading.Thread(
                target=rss.check, daemon=True,
                args=(feeds, words, set(self.seen), self.client.state_dir,
                      self.rss_queue, self.client.notices))
            self.rss_thread.start()

    def tick(self):
        extras.tick(self)
        for key in self.client.ready():
            if key not in self.asking:
                self.asking.add(key)
                QTimer.singleShot(0, lambda key=key: self.ask_magnet(key))
        limit = self.prefs()["ratio"]
        own = json.loads(self.settings.value("ratios", "{}"))
        for s in self.client.list_snapshots():
            if s.progress >= 1 and s.info_hash in self.unfinished:
                self.unfinished.discard(s.info_hash)
                self.tray.showMessage("Download complete", s.name)
            elif s.state == "Downloading":
                self.unfinished.add(s.info_hash)
            cap = own.get(s.info_hash) or limit
            if cap and s.state == "Seeding" and self.client.ratio(s.info_hash) >= cap:
                self.client.pause(s.info_hash)
        while self.rss_queue:
            link, target = self.rss_queue.pop(0)
            try:
                if target.startswith("magnet:"):
                    self.client.add_magnet(target)
                else:
                    self.client.add_torrent_file(target)
                    os.remove(target)
            except Exception as exc:
                self.client.notices.append(f"RSS: {exc}")
            self.seen.append(link)
            self.settings.setValue("rss_seen", json.dumps(self.seen[-500:]))
        while self.client.notices:
            self.tray.showMessage("Piecewise", self.client.notices.pop(0))

    # Closing
    def quit_app(self):
        self.quitting = True
        self.close()

    def closeEvent(self, event):
        if self.prefs()["tray"] and not self.quitting:
            self.hide()
            event.ignore()
            return
        self.tray.hide()
        super().closeEvent(event)
        QApplication.quit()

    # Multi-select, sorting and the add dialog
    def control(self, action):
        for key in self.selected():
            self.attempt(action, key)

    def remove(self):
        keys = self.selected()
        question = f"Remove {len(keys)} torrent(s) from the list? Downloaded files are kept."
        if keys and QMessageBox.question(self, "Remove", question) == QMessageBox.Yes:
            for key in keys:
                self.attempt(self.client.remove, key)

    def delete_files(self, keys):
        question = f"Delete {len(keys)} torrent(s) and their downloaded files? This can't be undone."
        if QMessageBox.question(self, "Delete files", question) == QMessageBox.Yes:
            for key in keys:
                self.attempt(self.client.delete, key)

    def show_menu(self, pos):
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        if not self.table.selectionModel().isRowSelected(row):
            self.table.selectRow(row)
        self.table.setCurrentCell(row, 0, QItemSelectionModel.NoUpdate)
        keys, c, menu = self.selected(), self.client, QMenu(self)

        def add(text, run):
            menu.addAction(text).triggered.connect(lambda _=False: run())

        for text, action in (
                ("Start", c.resume), ("Force start", c.force_start), ("Pause", c.pause),
                ("Force recheck", lambda k: c.call(k, "force_recheck")),
                ("Update trackers", lambda k: c.call(k, "force_reannounce")),
                ("Sequential download on/off", c.toggle_sequential),
                ("Move up in queue", lambda k: c.call(k, "queue_position_up")),
                ("Move down in queue", lambda k: c.call(k, "queue_position_down"))):
            add(text, lambda action=action: [self.attempt(action, k) for k in keys])
        if len(keys) == 1:
            key = keys[0]
            add("Limit this torrent's speed…", lambda: self.attempt(self.limit_one, key))
            add("Add tracker…", lambda: self.attempt(self.new_tracker, key))
            add("Move downloaded data…", lambda: self.attempt(self.relocate, key))
            add("Copy magnet link", lambda: QGuiApplication.clipboard().setText(c.magnet(key)))
            add("Edit or remove trackers…", lambda: self.attempt(more.edit_trackers, self, key))
            add("Add peer…", lambda: self.attempt(more.add_peer, self, key))
            add("Seed ratio limit…", lambda: self.attempt(more.ratio_limit, self, key))
            add("Super seeding on/off", lambda: self.attempt(c.toggle_super_seeding, key))
        add("Remove", self.remove)
        add("Remove and delete files…", lambda: self.delete_files(keys))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Open torrent", "", "Torrent files (*.torrent)")
        for path in paths:
            self.attempt(self.add_dialog, path)

    def add_dialog(self, path):
        choice = self.choose_files(*self.client.preview(path))
        if choice:
            self.client.add_with_options(path, *choice)

    def choose_files(self, name, files):
        """Returns (folder, wanted, start), or None if cancelled."""
        dialog = QDialog(self)
        dialog.setWindowTitle(name)
        dialog.resize(640, 460)
        folder = QLineEdit(self.client.default_save_path)
        browse = QPushButton("Choose folder…")
        browse.clicked.connect(lambda: folder.setText(
            QFileDialog.getExistingDirectory(dialog, "Save to", folder.text()) or folder.text()))
        listing = QListWidget()
        for file_name, length in files:
            item = QListWidgetItem(f"{file_name}   ({size(length)})", listing)
            item.setCheckState(Qt.Checked)
        start = QCheckBox("Start downloading now")
        start.setChecked(True)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        for widget in (folder, browse, listing, start, buttons):
            layout.addWidget(widget)
        if not dialog.exec():
            return None
        wanted = [listing.item(i).checkState() == Qt.Checked for i in range(listing.count())]
        return folder.text(), wanted, start.isChecked()

    def sort_by(self, column):
        previous, reverse = self.sort_state
        reverse = not reverse if column == previous else False
        self.sort_state = (column, reverse)
        self.client.order = (SORT_KEYS[column], reverse)
        order = Qt.DescendingOrder if reverse else Qt.AscendingOrder
        self.table.horizontalHeader().setSortIndicator(column, order)
        self.refresh()

    def ask_magnet(self, key):
        name = self.client.get_snapshot(key).name
        choice = self.choose_files(name, [(path, n) for path, n, _ in self.client.files(key)])
        if choice:
            self.attempt(self.client.choose, key, *choice)
        else:
            self.attempt(self.client.remove, key)
        self.asking.discard(key)

    def open_items(self, items):
        """Files and links from the command line, Explorer or a browser."""
        if items:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        for item in items:
            if item.startswith("magnet:"):
                self.attempt(self.client.add_magnet, item, True)
            elif item.lower().endswith(".torrent"):
                self.attempt(self.add_dialog, item)


def seconds_left(s):
    if s.progress >= 1:
        return 0
    return (s.total_size - s.downloaded) / s.download_rate if s.download_rate else float("inf")


SORT_KEYS = [  # one per table column
    lambda s: s.name.lower(), lambda s: s.state, lambda s: s.progress,
    lambda s: s.download_rate, lambda s: s.upload_rate, lambda s: s.num_seeds,
    lambda s: s.num_peers, seconds_left, lambda s: s.total_size,
]
