"""Drives the app's own code against stand-in libraries: python tests/smoke.py"""
import json
import os
import socket
import sys
import tempfile
import time
import traceback
import types
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import fakes  # must come before any app import
from fakes import ACTIONS, FILE, PENDING, SHOWN, STORE, TABLES, lt

TMP = tempfile.mkdtemp()
ONE, TWO, THREE, FOUR, FIVE = ("1" * 40, "2" * 40, "3" * 40, "4" * 40, "5" * 40)


def torrent(name, key):
    path = os.path.join(TMP, name + ".torrent")
    with open(path, "w") as f:
        json.dump({"name": name, "hash": key, "files": [["a.mp4", 10], ["b.exe", 5]]}, f)
    return path


FILE.update(dir=TMP, open=torrent("one", ONE), save=os.path.join(TMP, "out.torrent"))

from engine import rss  # noqa: E402
from engine.client import Client  # noqa: E402
from engine.session import SessionManager  # noqa: E402
from engine.storage import StorageError, safe_join  # noqa: E402
from ui import extras, main_window, more, windows  # noqa: E402
from ui.full_window import FullWindow  # noqa: E402


class App:
    def start(self):
        self.s = SessionManager()
        self.c = Client(self.s, os.path.join(TMP, "dl"), os.path.join(TMP, "state"))
        self.s.start()
        self.w = FullWindow(self.c)


app = App()


def run_pending():
    while PENDING:
        PENDING.pop(0)()


def clean():
    assert not SHOWN, SHOWN


def test_01_startup():
    sys.argv = ["app.py"]
    main_window.run(FullWindow)
    app.start()
    clean()


def test_02_add_with_dialog():
    app.w.add_files()
    clean()
    assert [s.name for s in app.c.list_snapshots()] == ["one"]


def test_03_duplicate_rejected():
    app.w.add_files()
    assert "already" in SHOWN.pop()


def test_04_magnet_asks_for_files():
    app.w.open_items(["magnet:?xt=urn:btih:" + TWO])
    clean()
    handle = app.c._handles[TWO]
    assert handle.flags() & lt.torrent_flags.upload_mode and not app.c.ready()
    handle.ti = lt.torrent_info(torrent("two", TWO))
    app.c._on_metadata(handle)
    app.w.tick()
    run_pending()
    clean()
    assert not handle.flags() & lt.torrent_flags.upload_mode and not app.c.choosing


def test_05_multi_select():
    app.w.refresh()
    app.w.table.sel = {0, 1}
    app.w.control(app.c.pause)
    assert all(s.is_paused for s in app.c.list_snapshots())
    app.w.control(app.c.resume)
    assert not any(s.is_paused for s in app.c.list_snapshots())
    clean()


def test_06_context_menus():
    ACTIONS.clear()
    app.w.table.selectRow(0)
    app.w.show_menu(fakes.Stub())
    for text, action in list(ACTIONS.items()):
        if not text.startswith("Remove"):
            action.fire()
    clean()
    ACTIONS.clear()
    app.w.table.selectRow(0)
    app.w.show_files()
    app.w.file_menu(fakes.Stub())
    ACTIONS["High"].fire()
    run_pending()
    clean()
    ACTIONS["Open"].fire()
    assert "hasn't started" in SHOWN.pop()
    ACTIONS["Rename…"].fire()
    clean()
    key = app.w.current()
    assert app.c.files(key)[0][0].endswith("renamed.mp4")
    try:
        app.c.rename_file(key, 0, "../escape")
        raise AssertionError("path accepted as a file name")
    except ValueError:
        pass


def test_07_toolbar_dialogs():
    FILE["on_exec"] = lambda: TABLES[-1].cellClicked.fns[0](0, 0)
    app.w.edit_schedule()
    assert STORE["schedule"][0] == "1"
    STORE["schedule"] = "0" * 168
    app.w.edit_limits()
    assert app.w.prefs()["port"] == 6881
    app.w.new_torrent()
    app.w.set_label()
    app.w.sort_by(0)
    app.w.sort_by(0)
    app.w.add_magnet()
    more.statistics(app.w)
    time.sleep(0.2)
    clean()
    assert os.path.exists(FILE["save"])


def test_08_state_survives_restart():
    app.c.pause(ONE)
    before = {s.info_hash: s.is_paused for s in app.c.list_snapshots()}
    app.c.save_all(wait=True)
    app.s.shutdown()
    app.start()
    after = {s.info_hash: s.is_paused for s in app.c.list_snapshots()}
    assert after == before, (before, after)
    assert THREE in app.c.choosing, "unfinished magnet choice was forgotten"
    clean()


def test_09_web_remote():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    STORE.update(web=True, web_port=port)
    app.w.apply_prefs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path, token=None, data=None):
        headers = {"X-Token": token} if token else {}
        request = urllib.request.Request(f"http://127.0.0.1:{port}/{path}", data, headers)
        with opener.open(request, timeout=5) as response:
            return response.read()

    assert b"Piecewise" in get("")
    for bad in (None, "wrong"):
        try:
            get("api", bad)
            raise AssertionError("request without the token was accepted")
        except urllib.error.HTTPError as exc:
            assert exc.code == 403
    app.c.resume(ONE)
    app.w.tick()
    assert json.loads(get("api", app.w.token))
    get("api", app.w.token, json.dumps({"a": "pause", "v": ONE}).encode())
    app.w.tick()
    assert app.c.get_snapshot(ONE).is_paused
    STORE["web"] = False
    app.w.apply_prefs()
    run_pending()
    clean()


def test_10_rss_and_atom():
    with open(torrent("five", FIVE), "rb") as f:
        body = f.read()
    pages = {
        "http://x/rss": b'<rss><channel><item><title>Linux ISO</title>'
                        b'<enclosure url="http://x/a.torrent"/></item></channel></rss>',
        "http://x/atom": b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>linux two</title>'
                         b'<link href="magnet:?xt=urn:btih:' + FOUR.encode() + b'"/></entry></feed>',
        "http://x/a.torrent": body,
    }
    real, rss.fetch = rss.fetch, lambda url: pages[url]
    found, notes = [], []
    try:
        rss.check(["http://x/rss", "http://x/atom|linux"], ["linux"], set(), TMP, found, notes)
    finally:
        rss.fetch = real
    assert len(found) == 2 and not notes, (found, notes)
    app.w.rss_queue.extend(found)
    app.w.tick()
    assert FIVE in app.c._handles and FOUR in app.c._handles


def test_11_ratio_limit():
    handle = app.c._handles[FIVE]
    handle.done = 1.0
    STORE["ratio"] = 0.5
    app.w.tick()
    STORE["ratio"] = 0.0
    assert handle.flags() & lt.torrent_flags.paused


def test_12_blocklist():
    path = os.path.join(TMP, "list.dat")
    with open(path, "w") as f:
        f.write("001.002.003.000 - 001.002.003.255 , 000 , bad\nname:5.6.7.8-5.6.7.9\n"
                "9.9.9.9 - 9.9.9.9 , 200 , allowed\njunk\n2001:db8::1 - 2001:db8::ff , 000 , v6\n")
    app.c.load_blocklist(path)
    assert app.c.notices.pop().endswith("3 ranges")


def test_13_unsafe_paths():
    for bad in ("../x", "/etc/passwd", "a/../../x"):
        try:
            safe_join(TMP, bad)
        except StorageError:
            continue
        raise AssertionError(bad)


def test_14_play_and_remove():
    app.w.refresh()
    app.w.table.selectRow(0)
    app.w.show_files()
    key = app.w.current()
    path = app.c.file_path(key, 0)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").close()
    extras.play(app.w, app.w.file_list.item(0))
    count = len(app.c.list_snapshots())
    app.w.remove()
    app.w.refresh()
    app.w.table.selectRow(0)
    app.w.delete_files(app.w.selected())
    assert len(app.c.list_snapshots()) == count - 2
    clean()


def test_15_windows_registry():
    registry = {}

    class Key:
        def __init__(self, path): self.path = path
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def create(root, path):
        registry.setdefault(path, {})
        return Key(path)

    def query(root, path):
        if path not in registry:
            raise OSError
        return registry[path].get("", "")

    def delete_value(key, name):
        if registry[key.path].pop(name, None) is None:
            raise FileNotFoundError

    sys.modules["winreg"] = types.SimpleNamespace(
        HKEY_CURRENT_USER=0, REG_SZ=1, CreateKey=create, QueryValue=query,
        SetValueEx=lambda key, name, _, kind, value: registry[key.path].update({name: value}),
        DeleteKey=lambda root, path: registry.pop(path, None), DeleteValue=delete_value)
    real, windows.os = windows.os, types.SimpleNamespace(name="nt", path=os.path)
    try:
        windows.register(True, True)
        assert any(p.endswith("magnet\\shell\\open\\command") for p in registry)
        windows.register(False, False)
        assert not any("magnet" in p for p in registry), registry
    finally:
        windows.os = real


def test_16_failing_handler_keeps_alerts_running():
    def boom(**_):
        raise RuntimeError("expected")
    app.s.events.subscribe("resume_data_ready", boom)
    app.c.add_torrent_file(torrent("six", "6" * 40))
    time.sleep(0.3)
    app.s.events.unsubscribe("resume_data_ready", boom)
    assert app.s._thread.is_alive(), "one error killed the alert thread"


def test_17_cancelled_magnet_is_forgotten():
    key = "7" * 40
    app.c.add_magnet("magnet:?xt=urn:btih:" + key, True)
    app.c.remove(key)
    app.c.add_magnet("magnet:?xt=urn:btih:" + key)
    assert key not in app.c.choosing, "cancelled magnet would pop up its dialog again"


def test_18_other_controls():
    key = "a" * 40
    app.c.add_torrent_file(torrent("ten", key))
    app.w.refresh()
    app.w.table.selectRow(app.w.keys.index(key))
    app.w.show_files()
    item = app.w.file_list.item(0)
    item.setCheckState("Unchecked")
    app.w.file_toggled(item)
    assert app.c.priorities(key)[0] == 0
    app.w.open_folder()
    app.w.selection_changed()
    for column in range(9):
        app.w.sort_by(column)
    app.w.sample()
    app.c.block_downloads()
    assert not app.c.idle()
    app.w.table.horizontalHeader().customContextMenuRequested.fns[-1](fakes.Stub())
    ACTIONS["Status"].triggered.fns[0](False)
    assert STORE["hidden_columns"] == "[1]"
    clean()


def test_19_drop_and_second_copy():
    path = torrent("nine", "9" * 40)
    url = types.SimpleNamespace(toLocalFile=lambda: path)
    data = types.SimpleNamespace(text=lambda: "", hasUrls=lambda: True, urls=lambda: [url])
    event = types.SimpleNamespace(mimeData=lambda: data, acceptProposedAction=lambda: None)
    app.w.dragEnterEvent(event)
    app.w.dropEvent(event)

    class Server:
        UserAccessOption = 1

        def __init__(self, parent):
            Server.last, self.newConnection = self, fakes.Signal()

        removeServer = staticmethod(lambda name: None)
        setSocketOptions = listen = lambda self, value: None

        def nextPendingConnection(self):
            return types.SimpleNamespace(
                readyRead=fakes.Signal(), bytesAvailable=lambda: 1,
                readAll=lambda: b"magnet:?xt=urn:btih:" + b"8" * 40)

    real, windows.QLocalServer = windows.QLocalServer, Server
    try:
        windows.listen(app.w)
        Server.last.newConnection.fns[0]()
        run_pending()
    finally:
        windows.QLocalServer = real
    assert "9" * 40 in app.c._handles and "8" * 40 in app.c._handles
    clean()


def test_20_shutdown_quit_and_close():
    calls = []
    real = extras.subprocess.Popen, fakes.Box.exec, extras.os
    extras.subprocess.Popen, fakes.Box.exec = calls.append, lambda self: 1
    extras.os = types.SimpleNamespace(name="nt")
    try:
        extras.finished(app.w, {"shutdown_done": True, "quit_done": False})
    finally:
        extras.subprocess.Popen, fakes.Box.exec, extras.os = real
    assert calls and calls[0][0] == "shutdown"
    extras.finished(app.w, {"shutdown_done": False, "quit_done": True})
    event = types.SimpleNamespace(ignore=lambda: calls.append("ignored"),
                                  accept=lambda: calls.append("accepted"))
    app.w.closeEvent(event)
    assert calls[-1] == "accepted" and not app.s._thread.is_alive()


if __name__ == "__main__":
    failed = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("ok  ", name)
            except Exception:
                failed += 1
                SHOWN.clear()
                print("FAIL", name)
                traceback.print_exc(limit=-3)
    print("failed:", failed)
    sys.exit(bool(failed))
