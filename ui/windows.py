"""One running copy, opening links, and (only if switched on) registry entries."""
import getpass
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = "piecewise-" + getpass.getuser()


def forward(items):
    """Hand files and links to a running copy. True if there is one."""
    socket = QLocalSocket()
    socket.connectToServer(NAME)
    if not socket.waitForConnected(500):
        return False
    socket.write("\n".join(items).encode() or b"show")
    socket.waitForBytesWritten(1000)
    return True


def listen(window):
    QLocalServer.removeServer(NAME)
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.UserAccessOption)

    def connected():
        socket = server.nextPendingConnection()

        def read():
            items = bytes(socket.readAll()).decode(errors="replace").split("\n")
            QTimer.singleShot(0, lambda: window.open_items(items))

        socket.readyRead.connect(read)
        if socket.bytesAvailable():
            read()

    server.newConnection.connect(connected)
    server.listen(NAME)


def command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{python}" "{os.path.abspath(sys.argv[0])}"'


def register(links, autostart):
    """Change only this user's entries, and only remove ones that point here."""
    if os.name != "nt":
        return
    import winreg
    user, classes = winreg.HKEY_CURRENT_USER, "Software\\Classes\\"
    opener = command() + ' "%1"'

    def write(path, value, name=""):
        with winreg.CreateKey(user, path) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    def read(path):
        try:
            return winreg.QueryValue(user, path)
        except OSError:
            return None

    magnet = classes + "magnet"
    if links:
        write(magnet, "URL:Magnet link")
        write(magnet, "", "URL Protocol")
        write(magnet + "\\shell\\open\\command", opener)
        write(classes + "Piecewise.torrent\\shell\\open\\command", opener)
        write(classes + ".torrent", "Piecewise.torrent")
    else:
        if read(magnet + "\\shell\\open\\command") == opener:
            for tail in ("\\shell\\open\\command", "\\shell\\open", "\\shell", ""):
                winreg.DeleteKey(user, magnet + tail)
        if read(classes + ".torrent") == "Piecewise.torrent":
            write(classes + ".torrent", "")
    with winreg.CreateKey(user, "Software\\Microsoft\\Windows\\CurrentVersion\\Run") as key:
        if autostart:
            winreg.SetValueEx(key, "Piecewise", 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, "Piecewise")
            except FileNotFoundError:
                pass
