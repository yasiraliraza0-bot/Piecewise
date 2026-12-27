"""Network preferences, watch folder, web remote and media player."""
import os
import secrets
import subprocess
import time
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMessageBox, QApplication, QDialog, QPushButton, QSlider, QVBoxLayout

from engine.webui import WebUI

from . import windows

MEDIA = (".mp4", ".mkv", ".webm", ".avi", ".mov", ".mp3", ".flac", ".ogg", ".wav", ".m4a")

SPEC = [
    ("proxy", "Proxy (socks5://user@host:port or http://host:port)", ""),
    ("require_encryption", "Require encrypted peers", False),
    ("ipfilter", "IP blocklist file (ipfilter.dat or P2P list)", ""),
    ("watch", "Watch this folder for .torrent files", ""),
    ("move_to", "Move finished downloads to", ""),
    ("web", "Web remote", False),
    ("web_lan", "Allow other devices on my network (not encrypted)", False),
    ("web_port", "Web remote port", 8080),
    ("quit_done", "Quit when all downloads finish", False),
    ("shutdown_done", "Shut down Windows when all downloads finish", False),
    ("connections", "Maximum connections", 200),
    ("slots", "Upload slots", 8),
    ("links", "Open magnet links and .torrent files with Piecewise", False),
    ("autostart", "Start with Windows", False),
]


def attempt(window, action, *args):
    try:
        action(*args)
    except Exception as exc:  # report it and keep running
        window.client.notices.append(str(exc))


def setup(window):
    window.windows_config = window.done_at = window.web = window.web_config = window.network_config = window.blocklist = None
    window.token = window.settings.value("web_token", "") or secrets.token_urlsafe(16)
    window.settings.setValue("web_token", window.token)
    link = window.tray.contextMenu().addAction("Copy web remote link")
    link.triggered.connect(lambda: QApplication.clipboard().setText(
        f"http://127.0.0.1:{window.prefs()['web_port']}/#{window.token}"))


def apply(window, p):
    if not hasattr(window, "web"):
        setup(window)
    window.client.connection_limits(p["connections"], p["slots"])
    if (p["links"], p["autostart"]) != window.windows_config:
        window.windows_config = (p["links"], p["autostart"])
        attempt(window, windows.register, p["links"], p["autostart"])
    network = (p["proxy"], p["require_encryption"])
    if network != window.network_config:
        window.network_config = network
        attempt(window, window.client.network, p, ask_password(window, p["proxy"]))
    if p["ipfilter"] != window.blocklist:
        window.blocklist = p["ipfilter"]
        attempt(window, window.client.load_blocklist, p["ipfilter"])
    config = (p["web_port"], p["web_lan"]) if p["web"] else None
    if config != window.web_config:
        if window.web:
            window.web.close()
        window.web, window.web_config = None, config
        if config:
            try:
                window.web = WebUI(window.token, *config)
                window.client.notices.append("Web remote is on. Copy its link from the tray icon menu.")
            except (OSError, OverflowError) as exc:
                window.client.notices.append(f"Web remote couldn't start: {exc}")


def tick(window):
    """Runs every second, before completion bookkeeping."""
    p, snapshots = window.prefs(), window.client.list_snapshots()
    for s in snapshots:
        if s.progress >= 1 and s.info_hash in window.unfinished:
            window.done_at = time.time()
            if p["move_to"]:
                attempt(window, window.client.move_data, s.info_hash, p["move_to"])
    if window.done_at and time.time() - window.done_at > 5 and window.client.idle():
        window.done_at = None
        finished(window, p)
    if p["watch"] and os.path.isdir(p["watch"]):
        for name in os.listdir(p["watch"]):
            path = os.path.join(p["watch"], name)
            # Wait a few seconds so a file that is still being written isn't read.
            if name.lower().endswith(".torrent") and time.time() - os.path.getmtime(path) > 3:
                attempt(window, window.client.add_torrent_file, path)
                attempt(window, os.replace, path, path + ".loaded")
    if window.web:
        window.web.state = [{"key": s.info_hash, "name": s.name, "state": s.state,
                             "progress": round(s.progress * 100, 1)} for s in snapshots]
        while window.web.commands:
            action, value = window.web.commands.pop(0)
            if action == "add" and value.startswith("magnet:"):
                attempt(window, window.client.add_magnet, value)
            elif action in ("pause", "resume", "remove"):
                attempt(window, getattr(window.client, action), value)


def play(window, item):
    key, row = window.current(), window.file_list.row(item)
    if not key:
        return
    path = window.client.file_path(key, row)
    if not path.lower().endswith(MEDIA) or not os.path.exists(path):
        window.client.notices.append("Only audio or video files that have started downloading can be played.")
        return
    window.client.stream(key)
    dialog = QDialog(window)
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    dialog.setWindowTitle(os.path.basename(path))
    dialog.resize(820, 520)
    video, slider = QVideoWidget(), QSlider(Qt.Horizontal)
    player, audio = QMediaPlayer(dialog), QAudioOutput(dialog)
    player.setAudioOutput(audio)
    player.setVideoOutput(video)
    toggle = QPushButton("Play or pause")
    toggle.clicked.connect(lambda: player.pause() if player.isPlaying() else player.play())
    player.durationChanged.connect(lambda ms: slider.setRange(0, ms))
    player.positionChanged.connect(slider.setValue)
    slider.sliderMoved.connect(player.setPosition)
    player.errorOccurred.connect(
        lambda _, text: dialog.setWindowTitle(f"Can't play this yet: {text}"))
    layout = QVBoxLayout(dialog)
    layout.addWidget(video, 1)
    layout.addWidget(slider)
    layout.addWidget(toggle)
    dialog.finished.connect(lambda _: player.stop())
    player.setSource(QUrl.fromLocalFile(path))
    player.play()
    dialog.show()


def ask_password(window, proxy):
    """The proxy password is asked for each time and never saved."""
    try:
        user = urlsplit(proxy).username
    except ValueError:
        user = None
    if not user:
        return ""
    password, ok = QInputDialog.getText(window, "Proxy password", f"Password for {user}:", QLineEdit.Password)
    return password if ok else None


def finished(window, p):
    if p["shutdown_done"] and os.name == "nt":
        window.showNormal()
        box = QMessageBox(QMessageBox.Warning, "Downloads finished",
                          "This PC will shut down in 60 seconds.", QMessageBox.Cancel, window)
        QTimer.singleShot(60_000, lambda: box.done(1))
        if box.exec() == 1:  # timed out without Cancel
            window.quit_app()  # saves torrent state first
            subprocess.Popen(["shutdown", "/s", "/t", "20"])
    elif p["quit_done"]:
        window.quit_app()
