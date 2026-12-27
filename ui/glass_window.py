"""Dark glass interface and extra features, layered over MainWindow."""
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMenu, QMessageBox, QSplitter, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
    QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from .main_window import MainWindow, size

QSS = """
QWidget { color: #e8e8e8; font-size: 13px; }
QMainWindow, QDialog, QMenu { background: #141414; }
QTableWidget, QListWidget, QLabel, QStatusBar, QStackedWidget, QStackedWidget > QWidget,
QTabWidget::pane, QHeaderView, QHeaderView::section { background: transparent; border: none; }
QHeaderView::section { color: #9c9c9c; padding: 6px; }
QListWidget::item { padding: 9px; border-radius: 12px; }
QListWidget::item:selected, QTableWidget::item:selected { background: rgba(255,255,255,34); color: white; }
QTabBar::tab { padding: 5px 16px; margin: 2px; border-radius: 12px; background: rgba(255,255,255,12); }
QTabBar::tab:selected { background: rgba(255,255,255,45); }
QToolButton, QPushButton { border: 1px solid rgba(255,255,255,55); background: rgba(255,255,255,18); }
QToolButton { min-width: 38px; min-height: 38px; border-radius: 20px; font-size: 16px; }
QPushButton { padding: 6px 18px; border-radius: 13px; }
QToolButton:hover, QPushButton:hover { background: rgba(255,255,255,55); border-color: white; }
QLineEdit { border: 1px solid rgba(255,255,255,65); border-radius: 17px; background: rgba(0,0,0,110); padding: 7px 14px; }
QMenu { border: 1px solid #555; padding: 6px; }
QMenu::item { padding: 6px 22px; }
QMenu::item:selected { background: #353535; }
QSplitter::handle { background: transparent; }
QScrollBar:vertical { width: 8px; background: transparent; }
QScrollBar::handle:vertical { background: rgba(255,255,255,55); border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


def white(alpha):
    return QColor(255, 255, 255, alpha)


class Backdrop(QWidget):
    def paintEvent(self, _):
        painter = QPainter(self)
        fade = QLinearGradient(self.rect().topRight(), self.rect().bottomLeft())
        fade.setColorAt(0, QColor("#2a2a2a"))
        fade.setColorAt(1, QColor("#040404"))
        painter.fillRect(self.rect(), fade)


class Glass(QFrame):
    """A rounded pane with a diagonal reflection and lit top and bottom edges."""

    def __init__(self, *widgets, horizontal=False):
        super().__init__()
        box = (QHBoxLayout if horizontal else QVBoxLayout)(self)
        box.setContentsMargins(12, 12, 12, 12)
        for widget in widgets:
            box.addWidget(widget)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        shape = QPainterPath()
        shape.addRoundedRect(r, 18, 18)
        fill = QLinearGradient(r.topLeft(), r.bottomLeft())
        fill.setColorAt(0, white(24))
        fill.setColorAt(1, white(7))
        p.fillPath(shape, fill)
        sheen = QPainterPath(r.topLeft())
        sheen.lineTo(r.topRight())
        sheen.lineTo(r.right(), r.top() + r.height() * 0.2)
        sheen.quadTo(r.center(), QPointF(r.left(), r.top() + r.height() * 0.75))
        sheen.closeSubpath()
        p.fillPath(sheen.intersected(shape), white(11))
        p.setPen(QPen(white(75), 1.2))
        p.drawPath(shape)
        glow = QLinearGradient(r.left(), 0, r.right(), 0)
        glow.setColorAt(0.22, white(0))
        glow.setColorAt(0.5, white(240))
        glow.setColorAt(0.78, white(0))
        p.setPen(QPen(QBrush(glow), 2))
        for y in (r.top(), r.bottom()):
            p.drawLine(QPointF(r.left() + 18, y), QPointF(r.right() - 18, y))


class Pill(QStyledItemDelegate):
    """Progress drawn as a glass pill."""

    def paint(self, p, option, index):
        value = index.data(Qt.UserRole) or 0.0
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        track = QRectF(option.rect).adjusted(5, 7, -5, -7)
        radius = track.height() / 2
        p.setPen(QPen(white(70), 1))
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawRoundedRect(track, radius, radius)
        if value > 0:
            done = QRectF(track)
            done.setWidth(max(track.height(), track.width() * value))
            p.setPen(Qt.NoPen)
            p.setBrush(white(105))
            p.drawRoundedRect(done, radius, radius)
        p.setPen(white(255))
        p.drawText(track, Qt.AlignCenter, f"{value:.1%}")
        p.restore()


class Graph(QWidget):
    """Last two minutes of total speed."""

    def __init__(self):
        super().__init__()
        self.data = deque(maxlen=120)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        peak = max([1024] + [max(sample) for sample in self.data])
        step = self.width() / 119
        for series, alpha in ((0, 240), (1, 100)):
            p.setPen(QPen(white(alpha), 2))
            p.drawPolyline(QPolygonF([
                QPointF(x * step, self.height() - 4 - sample[series] / peak * (self.height() - 26))
                for x, sample in enumerate(self.data)]))
        p.setPen(white(160))
        p.drawText(6, 14, f"Peak {size(peak)}/s. Download is bright, upload is dim.")


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
    table.verticalHeader().hide()
    table.setShowGrid(False)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    return table


def fill(table, rows):
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            table.setItem(r, c, QTableWidgetItem(str(value)))


class GlassWindow(MainWindow):
    def __init__(self, client):
        super().__init__(client)
        app = QApplication.instance()
        palette = QPalette()
        for role, color in ((QPalette.Window, "#141414"), (QPalette.Base, "#181818"),
                            (QPalette.Text, "#e8e8e8"), (QPalette.WindowText, "#e8e8e8"),
                            (QPalette.Button, "#242424"), (QPalette.ButtonText, "#eeeeee"),
                            (QPalette.Highlight, "#666666"), (QPalette.PlaceholderText, "#888888")):
            palette.setColor(role, QColor(color))
        app.setPalette(palette)
        app.setStyleSheet(QSS)

        tabs = self.findChild(QTabWidget)
        self.peers = make_table(["Address", "Client", "Progress", "Down", "Up"])
        self.trackers = make_table(["Tracker", "Tier"])
        self.graph = Graph()
        for widget, name in ((self.peers, "Peers"), (self.trackers, "Trackers"), (self.graph, "Speed")):
            tabs.addTab(widget, name)
        self.table.setItemDelegateForColumn(2, Pill(self.table))
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setAlternatingRowColors(False)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_menu)

        self.search = QLineEdit(placeholderText="Search torrents")
        self.search.setFixedWidth(230)
        self.search.textChanged.connect(lambda _: self.refresh())
        title = QLabel("Piecewise")
        title.setStyleSheet("font-size: 21px; font-weight: 300; padding: 0 14px;")
        top = Glass(title, horizontal=True)
        for glyph, tip, action in (
                ("＋", "Add torrent", self.add_files), ("∩", "Add magnet link", self.add_magnet),
                ("▶", "Start", lambda: self.control(client.resume)),
                ("❚❚", "Pause", lambda: self.control(client.pause)),
                ("✕", "Remove", self.remove), ("↗", "Open folder", self.open_folder),
                ("⚙", "Speed limits", self.edit_limits)):
            button = QToolButton(text=glyph, toolTip=tip)
            button.clicked.connect(lambda _=False, run=action: run())
            top.layout().addWidget(button)
        top.layout().addStretch()
        top.layout().addWidget(self.search)

        right = QSplitter(Qt.Vertical)
        right.setHandleWidth(10)
        right.addWidget(Glass(self.table))
        right.addWidget(Glass(tabs))
        right.setSizes([400, 240])
        self.sidebar.setFixedWidth(165)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(Glass(self.sidebar))
        body.addWidget(right, 1)
        root = Backdrop()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 8)
        layout.setSpacing(12)
        layout.addWidget(top)
        layout.addLayout(body, 1)
        self.removeToolBar(self.findChild(QToolBar))
        self.setCentralWidget(root)
        self.setAcceptDrops(True)
        self.timer.timeout.connect(self.sample)
        self.refresh()

    def sample(self):
        snapshots = self.client.list_snapshots()
        self.graph.data.append((sum(s.download_rate for s in snapshots),
                                sum(s.upload_rate for s in snapshots)))
        self.graph.update()

    def refresh(self):
        super().refresh()
        if not hasattr(self, "search"):  # still inside MainWindow.__init__
            return
        text = self.search.text().lower()
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, text not in self.table.item(row, 0).text().lower())
        key = self.current()
        fill(self.peers, self.client.peers(key) if key else [])
        fill(self.trackers, self.client.trackers(key) if key else [])

    def show_menu(self, pos):
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        self.table.selectRow(row)
        key, c = self.current(), self.client
        menu = QMenu(self)
        for text, action in (
                ("Start", lambda: c.resume(key)), ("Force start", lambda: c.force_start(key)),
                ("Pause", lambda: c.pause(key)),
                ("Force recheck", lambda: c.call(key, "force_recheck")),
                ("Update trackers", lambda: c.call(key, "force_reannounce")),
                ("Sequential download on/off", lambda: c.toggle_sequential(key)),
                ("Move up in queue", lambda: c.call(key, "queue_position_up")),
                ("Move down in queue", lambda: c.call(key, "queue_position_down")),
                ("Limit this torrent's speed…", lambda: self.limit_one(key)),
                ("Add tracker…", lambda: self.new_tracker(key)),
                ("Move downloaded data…", lambda: self.relocate(key)),
                ("Copy magnet link", lambda: QGuiApplication.clipboard().setText(c.magnet(key))),
                ("Remove", self.remove), ("Remove and delete files…", lambda: self.delete_data(key))):
            menu.addAction(text).triggered.connect(lambda _=False, run=action: self.attempt(run))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def limit_one(self, key):
        down, ok = QInputDialog.getInt(self, "Torrent limit", "Download KB/s (0 = unlimited):", 0, 0, 10**6)
        if not ok:
            return
        up, ok = QInputDialog.getInt(self, "Torrent limit", "Upload KB/s (0 = unlimited):", 0, 0, 10**6)
        if ok:
            self.client.limit(key, down, up)

    def new_tracker(self, key):
        url, ok = QInputDialog.getText(self, "Add tracker", "Tracker URL:")
        if ok and url.strip():
            self.client.add_tracker(key, url.strip())

    def relocate(self, key):
        folder = QFileDialog.getExistingDirectory(self, "Move data to")
        if folder:
            self.client.move_data(key, folder)

    def delete_data(self, key):
        question = "Delete this torrent and its downloaded files? This can't be undone."
        if QMessageBox.question(self, "Delete files", question) == QMessageBox.Yes:
            self.client.delete(key)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().text().startswith("magnet:"):
            event.acceptProposedAction()

    def dropEvent(self, event):
        data = event.mimeData()
        if data.text().startswith("magnet:"):
            self.attempt(self.client.add_magnet, data.text(), True)
            return
        for url in data.urls():
            if url.toLocalFile().lower().endswith(".torrent"):
                QTimer.singleShot(0, lambda path=url.toLocalFile(): self.attempt(self.add_dialog, path))
