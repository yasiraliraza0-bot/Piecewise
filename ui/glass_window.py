"""Dark glass interface and extra features, layered over MainWindow."""
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMenu, QMessageBox, QSplitter, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
    QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from .main_window import MainWindow, size

QSS = """
QWidget {
    color: #F8FAFC;
    font-family: "Inter", "Segoe UI", sans-serif;
    font-size: 13px;
    selection-background-color: rgba(228, 184, 99, 70);
    selection-color: #FFFDF8;
}
QMainWindow, QDialog { background: #070709; }
QMenu {
    background: rgba(20, 20, 24, 246);
    border: 1px solid rgba(255,255,255,48);
    border-top: 1px solid rgba(255,255,255,105);
    border-radius: 12px;
    padding: 7px;
}
QMenu::item {
    color: #E8EBF0;
    padding: 9px 28px 9px 12px;
    border-radius: 8px;
}
QMenu::item:selected { background: rgba(255,255,255,24); color: #FFFFFF; }
QMenu::separator { height: 1px; background: rgba(255,255,255,22); margin: 5px 8px; }

QTableWidget, QListWidget, QLabel, QStatusBar, QStackedWidget,
QStackedWidget > QWidget, QTabWidget::pane, QHeaderView {
    background: transparent;
    border: none;
}
QTableWidget {
    color: #E6EAF0;
    alternate-background-color: rgba(255,255,255,5);
    outline: 0;
    gridline-color: transparent;
}
QTableWidget::item {
    padding: 9px 10px;
    border-bottom: 1px solid rgba(255,255,255,10);
}
QTableWidget::item:selected {
    background: rgba(255,255,255,20);
    color: #FFFFFF;
}
QHeaderView::section {
    color: #758092;
    background: rgba(255,255,255,4);
    border: none;
    border-bottom: 1px solid rgba(255,255,255,20);
    padding: 11px 9px;
    font-size: 10px;
    font-weight: 700;
}
QListWidget#sidebar { background: transparent; border: none; padding: 5px; }
QListWidget#sidebar::item {
    color: #98A1AE;
    padding: 11px 12px;
    margin: 2px 1px;
    border: 1px solid transparent;
    border-radius: 10px;
}
QListWidget#sidebar::item:hover { color: #F8FAFC; background: rgba(255,255,255,10); }
QListWidget#sidebar::item:selected {
    color: #FFFFFF;
    background: rgba(255,255,255,19);
    border: 1px solid rgba(255,255,255,32);
}
QTabWidget::pane { border: none; padding-top: 7px; }
QTabBar::tab {
    color: #87909D;
    background: rgba(255,255,255,8);
    border: 1px solid rgba(255,255,255,13);
    border-radius: 9px;
    padding: 8px 15px;
    margin: 2px 4px 7px 0;
}
QTabBar::tab:hover { color: #FFFFFF; background: rgba(255,255,255,16); }
QTabBar::tab:selected {
    color: #F5D9A2;
    background: rgba(228,184,99,19);
    border: 1px solid rgba(228,184,99,65);
}
QToolButton, QPushButton {
    color: #E9EDF3;
    background: rgba(255,255,255,12);
    border: 1px solid rgba(255,255,255,31);
    border-top: 1px solid rgba(255,255,255,58);
    border-radius: 11px;
    padding: 7px 12px;
}
QToolButton { min-width: 38px; min-height: 38px; font-size: 15px; }
QPushButton { min-height: 30px; }
QToolButton:hover, QPushButton:hover {
    color: #FFFFFF;
    background: rgba(255,255,255,23);
    border: 1px solid rgba(255,255,255,75);
}
QToolButton:pressed, QPushButton:pressed {
    background: rgba(255,255,255,10);
    padding-top: 8px;
}
QToolButton#primaryAction {
    color: #F8E7C4;
    background: rgba(228,184,99,31);
    border: 1px solid rgba(228,184,99,82);
    border-top: 1px solid rgba(255,228,174,130);
}
QToolButton#primaryAction:hover { background: rgba(228,184,99,53); }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    color: #F8FAFC;
    background: rgba(4,5,7,130);
    border: 1px solid rgba(255,255,255,34);
    border-top: 1px solid rgba(255,255,255,58);
    border-radius: 11px;
    padding: 9px 12px;
    selection-background-color: rgba(228,184,99,90);
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid rgba(228,184,99,115);
    background: rgba(12,12,15,210);
}
QLineEdit::placeholder { color: #667181; }
QCheckBox { color: #CBD2DC; spacing: 9px; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    border: 1px solid rgba(255,255,255,65);
    border-radius: 5px;
    background: rgba(255,255,255,9);
}
QCheckBox::indicator:checked {
    background: #D8B16F;
    border: 1px solid #F0D49E;
}
QSplitter::handle { background: transparent; }
QScrollBar:vertical, QScrollBar:horizontal { background: transparent; border: none; width: 8px; height: 8px; margin: 2px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: rgba(255,255,255,42);
    border-radius: 4px;
    min-height: 28px;
    min-width: 28px;
}
QScrollBar::handle:hover { background: rgba(255,255,255,78); }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QStatusBar {
    color: #7D8795;
    background: rgba(8,9,12,140);
    border-top: 1px solid rgba(255,255,255,15);
    padding: 3px 10px;
    font-size: 11px;
}
QToolTip {
    color: #F8FAFC;
    background: #17191D;
    border: 1px solid rgba(255,255,255,55);
    padding: 6px 9px;
    border-radius: 7px;
}
"""


def white(alpha):
    return QColor(255, 255, 255, alpha)


def _make_noise_texture():
    image = QImage(128, 128, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    seed = 9173
    for y in range(128):
        for x in range(128):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            alpha = 4 + (seed % 7)
            image.setPixel(x, y, QColor(255, 255, 255, alpha).rgba())
    return image


_NOISE_TEXTURE = _make_noise_texture()


class Backdrop(QWidget):
    """Paints the dark metallic atmosphere behind translucent glass panels."""

    def _paint_well(self, painter, x, y, radius, color, alpha):
        glow = QRadialGradient(QPointF(x, y), radius)
        glow.setColorAt(0.0, QColor(color[0], color[1], color[2], alpha))
        glow.setColorAt(0.45, QColor(color[0], color[1], color[2], int(alpha * 0.36)))
        glow.setColorAt(1.0, QColor(color[0], color[1], color[2], 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(QPointF(x, y), radius, radius)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        width, height = rect.width(), rect.height()
        p.fillRect(rect, QColor("#070709"))

        # Soft silver light wells give the glass something to refract.
        self._paint_well(p, width * 0.18, height * 0.18, max(width, height) * 0.62,
                         (182, 192, 204), 17)
        self._paint_well(p, width * 0.91, height * 0.76, max(width, height) * 0.58,
                         (150, 164, 181), 16)
        self._paint_well(p, width * 0.63, height * 0.04, max(width, height) * 0.30,
                         (219, 205, 177), 11)

        # Fine architectural grid, deliberately kept below the panel contrast.
        grid_pen = QPen(QColor(255, 255, 255, 7), 1)
        p.setPen(grid_pen)
        step = 36
        for x in range(0, width, step):
            p.drawLine(x, 0, x, height)
        for y in range(0, height, step):
            p.drawLine(0, y, width, y)

        # Broad, restrained chrome sweeps echo the reference image without
        # competing with the transfer list or making text harder to read.
        ribbon_a = QPainterPath()
        ribbon_a.moveTo(-width * 0.12, height * 0.30)
        ribbon_a.cubicTo(width * 0.13, height * 0.02, width * 0.19, height * 0.48,
                         width * 0.46, height * 0.43)
        ribbon_a.cubicTo(width * 0.68, height * 0.39, width * 0.75, height * 0.83,
                         width * 1.12, height * 0.57)
        chrome = QLinearGradient(0, height * 0.1, width, height * 0.85)
        chrome.setColorAt(0.0, QColor(255, 255, 255, 0))
        chrome.setColorAt(0.22, QColor(224, 230, 236, 5))
        chrome.setColorAt(0.39, QColor(225, 230, 238, 17))
        chrome.setColorAt(0.53, QColor(255, 255, 255, 4))
        chrome.setColorAt(0.76, QColor(205, 214, 225, 12))
        chrome.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(QBrush(chrome), max(52, width * 0.085), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(ribbon_a)

        ribbon_b = QPainterPath()
        ribbon_b.moveTo(width * 0.22, height * 1.08)
        ribbon_b.cubicTo(width * 0.42, height * 0.77, width * 0.54, height * 0.21,
                         width * 0.80, -height * 0.12)
        silver = QLinearGradient(width * 0.15, height, width * 0.92, 0)
        silver.setColorAt(0.0, QColor(255, 255, 255, 0))
        silver.setColorAt(0.36, QColor(215, 221, 230, 4))
        silver.setColorAt(0.56, QColor(235, 239, 244, 15))
        silver.setColorAt(0.75, QColor(255, 255, 255, 3))
        silver.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(QBrush(silver), max(24, width * 0.035), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(ribbon_b)

        # A tiny tiled grain layer keeps the surface from looking digitally flat.
        p.setPen(Qt.NoPen)
        p.setOpacity(0.78)
        p.fillRect(rect, QBrush(_NOISE_TEXTURE))
        p.setOpacity(1.0)


class Glass(QFrame):
    """A rounded, softly elevated pane with specular top-edge lighting."""

    def __init__(self, *widgets, horizontal=False):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        box = (QHBoxLayout if horizontal else QVBoxLayout)(self)
        box.setContentsMargins(15, 14, 15, 14)
        box.setSpacing(10)
        for widget in widgets:
            box.addWidget(widget)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 13)
        shadow.setColor(QColor(0, 0, 0, 170))
        self.setGraphicsEffect(shadow)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        shape = QPainterPath()
        shape.addRoundedRect(r, 19, 19)

        # Dark translucent body plus a narrow overhead sheen.
        p.fillPath(shape, QColor(18, 18, 22, 218))
        sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
        sheen.setColorAt(0.0, QColor(255, 255, 255, 22))
        sheen.setColorAt(0.16, QColor(255, 255, 255, 8))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 2))
        p.fillPath(shape, QBrush(sheen))

        p.save()
        p.setClipPath(shape)
        top_glow = QLinearGradient(r.topLeft(), QPointF(r.left(), r.top() + 42))
        top_glow.setColorAt(0.0, QColor(255, 255, 255, 23))
        top_glow.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(r, QBrush(top_glow))
        p.restore()

        p.setPen(QPen(QColor(255, 255, 255, 48), 1))
        p.drawPath(shape)
        p.setPen(QPen(QColor(255, 255, 255, 112), 1))
        p.drawLine(QPointF(r.left() + 20, r.top() + 0.5),
                   QPointF(r.right() - 20, r.top() + 0.5))
        p.setPen(QPen(QColor(0, 0, 0, 115), 1))
        p.drawLine(QPointF(r.left() + 22, r.bottom() - 0.5),
                   QPointF(r.right() - 22, r.bottom() - 0.5))


class Pill(QStyledItemDelegate):
    """A compact progress meter with a warm active-state highlight."""

    def paint(self, p, option, index):
        value = index.data(Qt.UserRole) or 0.0
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        track = QRectF(option.rect).adjusted(7, 9, -7, -9)
        radius = track.height() / 2
        p.setPen(QPen(QColor(255, 255, 255, 32), 1))
        p.setBrush(QColor(0, 0, 0, 118))
        p.drawRoundedRect(track, radius, radius)
        if value > 0:
            done = QRectF(track)
            done.setWidth(max(track.height(), track.width() * min(1.0, value)))
            fill = QLinearGradient(done.topLeft(), done.bottomLeft())
            fill.setColorAt(0.0, QColor(244, 211, 153, 235))
            fill.setColorAt(1.0, QColor(191, 145, 74, 220))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(fill))
            p.drawRoundedRect(done, radius, radius)
        p.setPen(QColor(255, 255, 255, 245))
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
        for role, color in ((QPalette.Window, "#070709"), (QPalette.Base, "#101115"),
                            (QPalette.Text, "#F8FAFC"), (QPalette.WindowText, "#F8FAFC"),
                            (QPalette.Button, "#191A1F"), (QPalette.ButtonText, "#F8FAFC"),
                            (QPalette.Highlight, "#A77C3F"), (QPalette.PlaceholderText, "#64748B")):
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

        brand = QWidget()
        brand_layout = QVBoxLayout(brand)
        brand_layout.setContentsMargins(0, 0, 14, 0)
        brand_layout.setSpacing(1)
        title = QLabel("PIECEWISE")
        title.setStyleSheet("font-size: 21px; font-weight: 750; letter-spacing: 2px; color: #F8FAFC;")
        subtitle = QLabel("TORRENT TRANSFER STUDIO")
        subtitle.setStyleSheet("font-size: 9px; font-weight: 650; letter-spacing: 1.5px; color: #788392;")
        brand_layout.addWidget(title)
        brand_layout.addWidget(subtitle)

        top = Glass(brand, horizontal=True)
        top.layout().setSpacing(8)
        top.setMinimumHeight(76)
        for glyph, tip, action in (
                ("＋", "Add torrent", self.add_files), ("∩", "Add magnet link", self.add_magnet),
                ("▶", "Start selected", lambda: self.control(client.resume)),
                ("Ⅱ", "Pause selected", lambda: self.control(client.pause)),
                ("×", "Remove selected", self.remove),
                ("↗", "Open download folder", self.open_folder),
                ("⚙", "Preferences and speed limits", self.edit_limits)):
            button = QToolButton(text=glyph, toolTip=tip)
            if glyph == "＋":
                button.setObjectName("primaryAction")
            button.setMinimumSize(40, 40)
            button.clicked.connect(lambda _=False, run=action: run())
            top.layout().addWidget(button)
        top.layout().addStretch()

        self.search = QLineEdit(placeholderText="Search transfers")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(250)
        self.search.setMinimumHeight(40)
        self.search.textChanged.connect(lambda _: self.refresh())
        top.layout().addWidget(self.search)

        right = QSplitter(Qt.Vertical)
        right.setHandleWidth(10)
        right.addWidget(Glass(self.table))
        right.addWidget(Glass(tabs))
        right.setSizes([420, 240])
        self.sidebar.setFixedWidth(182)
        self.sidebar.setSpacing(4)
        self.sidebar.setFrameShape(QFrame.NoFrame)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.horizontalHeader().setMinimumHeight(40)
        self.table.setWordWrap(False)
        self.general.setStyleSheet("color: #A9B2BF; padding: 10px; line-height: 1.5;")
        self.file_list.setSpacing(4)

        body = QHBoxLayout()
        body.setSpacing(13)
        body.addWidget(Glass(self.sidebar))
        body.addWidget(right, 1)
        root = Backdrop()
        root.setObjectName("piecewiseBackdrop")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 18, 18, 10)
        layout.setSpacing(13)
        layout.addWidget(top)
        layout.addLayout(body, 1)
        self.removeToolBar(self.findChild(QToolBar))
        self.setCentralWidget(root)
        self.statusBar().setFixedHeight(30)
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
