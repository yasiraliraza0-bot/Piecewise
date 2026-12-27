"""Stand-ins for PySide6 and libtorrent so the app's own code can run without them.
Passing tests say nothing about the real libraries' APIs or how the window looks."""
import json
import re
import sys
import time
import types

FILE, STORE, SHOWN, ACTIONS, PENDING, TABLES = {}, {}, [], {}, [], []


class Flag(str):
    __or__ = __ror__ = __and__ = lambda self, other: self

    def __call__(self, *a, **k):
        return Stub()


class Meta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Flag(name)


class Stub(metaclass=Meta):
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Stub()

    def __call__(self, *a, **k):
        return Stub()

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    __add__ = __sub__ = lambda self, other: 0


class Signal:
    def __init__(self):
        self.fns = []

    def connect(self, fn):
        self.fns.append(fn)


class Window(Stub):  # strict, so a mistyped self.attribute fails
    QT = {"setWindowTitle", "resize", "addToolBar", "setCentralWidget", "statusBar", "findChild",
          "removeToolBar", "setAcceptDrops", "showNormal", "raise_", "activateWindow", "hide",
          "close", "show"}

    def __getattr__(self, name):
        if name in self.QT:
            return Stub()
        raise AttributeError(name)


class Item(Stub):
    def __init__(self, text="", owner=None):
        self._text, self._data, self._check = text, {}, None
        if isinstance(owner, List):
            owner.items.append(self)

    def text(self): return self._text
    def setText(self, text): self._text = text
    def data(self, role): return self._data.get(role)
    def setData(self, role, value): self._data[role] = value
    def checkState(self): return self._check
    def setCheckState(self, state): self._check = state


class Index(Stub):
    def __init__(self, row): self._row = row
    def row(self): return self._row


class List(Stub):
    def __init__(self, *a, **k): self.items, self.cur = [], -1
    def addItems(self, texts): [Item(t, self) for t in texts]
    def clear(self): self.items = []
    def count(self): return len(self.items)
    def item(self, row): return self.items[row]
    def row(self, item): return self.items.index(item)
    def setCurrentRow(self, row): self.cur = row
    def currentRow(self): return self.cur
    def indexAt(self, pos): return Index(0)


class Table(Stub):
    def __init__(self, *a, **k):
        self.cells, self.n, self.cur, self.sel, self.hidden = {}, 0, -1, set(), set()
        self.cellClicked = Signal()
        TABLES.append(self)
        self._header = Stub()
        self._header.customContextMenuRequested = Signal()

    def horizontalHeader(self): return self._header

    def setRowCount(self, n):
        self.n, self.cur = n, min(self.cur, n - 1)
        self.sel = {r for r in self.sel if r < n}

    def rowCount(self): return self.n
    def item(self, r, c): return self.cells.get((r, c))
    def setItem(self, r, c, item): self.cells[r, c] = item
    def currentRow(self): return self.cur
    def setCurrentCell(self, r, c, mode=None): self.cur = r
    def selectRow(self, r): self.cur, self.sel = r, {r}
    def clearSelection(self): self.sel = set()
    def isRowHidden(self, r): return r in self.hidden
    def setRowHidden(self, r, on): (self.hidden.add if on else self.hidden.discard)(r)
    def rowAt(self, y): return 0
    def model(self): return types.SimpleNamespace(index=lambda r, c: Index(r))

    def selectionModel(self):
        return types.SimpleNamespace(
            selectedRows=lambda: [Index(r) for r in self.sel],
            isRowSelected=lambda r: r in self.sel,
            select=lambda index, mode: self.sel.add(index.row()))


class Settings(Stub):
    def value(self, key, default=None, type=None):
        value = STORE.get(key, default)
        return type(value) if type else value

    def setValue(self, key, value): STORE[key] = value


class Combo(Stub):
    def __init__(self, *a): self.texts, self.cur = [], ""
    def addItems(self, texts):
        self.texts += texts
        self.cur = self.cur or texts[0]
    def clear(self): self.texts, self.cur = [], ""
    def currentText(self): return self.cur
    def setCurrentText(self, text):
        if text in self.texts:
            self.cur = text


class Value(Stub):
    def __init__(self, value="", *a, **k): self.v = value if isinstance(value, str) else ""
    def text(self): return self.v
    def value(self): return self.v
    def setText(self, v): self.v = v
    setValue = setChecked = setText
    def isChecked(self): return bool(self.v)


class Line(Value): pass
class Check(Value): pass
class Spin(Value): pass


class Action(Stub):
    def __init__(self): self.triggered = Signal()
    def fire(self):
        for fn in self.triggered.fns:
            fn()


class Menu(Stub):
    def addAction(self, text):
        ACTIONS[text] = action = Action()
        return action


class Box(Stub):
    def __init__(self, *a, **k): self.buttons = []
    warning = staticmethod(lambda parent, title, text: SHOWN.append(text))
    information = staticmethod(lambda *a: None)
    question = staticmethod(lambda *a: Flag("Yes"))
    def addButton(self, *a):
        self.buttons.append(object())
        return self.buttons[-1]
    def clickedButton(self): return self.buttons[0]
    def exec(self): return 0


class Dialog(Stub):
    def exec(self):
        hook = FILE.pop("on_exec", None)
        if hook:
            hook()
        return 1


class Timer(Stub):
    def __init__(self, *a, **k): self.timeout = Signal()
    singleShot = staticmethod(lambda ms, fn: PENDING.append(fn))


def ask_text(parent, title, *a, **k):
    answers = {"Add magnet": "magnet:?xt=urn:btih:" + "3" * 40, "Add peer": "1.2.3.4:6881",
               "Rename file": "renamed.mp4"}
    return answers.get(title, "udp://tracker.example:80"), True


class Input(Stub):
    getText = staticmethod(ask_text)
    getMultiLineText = staticmethod(lambda *a: ("udp://one.example:80\nudp://two.example:80", True))
    getInt = staticmethod(lambda *a: (5, True))
    getDouble = staticmethod(lambda *a: (1.5, True))
    getItem = staticmethod(lambda *a: ("linux", True))


class Files(Stub):
    getOpenFileNames = staticmethod(lambda *a: ([FILE["open"]], ""))
    getOpenFileName = staticmethod(lambda *a: (FILE["open"], ""))
    getExistingDirectory = staticmethod(lambda *a: FILE["dir"])
    getSaveFileName = staticmethod(lambda *a: (FILE["save"], ""))


class Paths(Stub):
    writableLocation = staticmethod(lambda *a: FILE["dir"])


def qt_module(name, **known):
    module = types.ModuleType(name)

    def missing(attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        module.__dict__[attr] = Meta(attr, (Stub,), {})
        return module.__dict__[attr]

    module.__getattr__ = missing
    module.__dict__.update(known)
    sys.modules[name] = module


qt_module("PySide6")
qt_module("PySide6.QtCore", QSettings=Settings, QStandardPaths=Paths, QTimer=Timer)
qt_module("PySide6.QtGui")
qt_module("PySide6.QtWidgets", QMainWindow=Window, QTableWidget=Table, QTableWidgetItem=Item,
          QListWidget=List, QListWidgetItem=Item, QComboBox=Combo, QLineEdit=Line, QCheckBox=Check,
          QSpinBox=Spin, QDoubleSpinBox=Spin, QMenu=Menu, QMessageBox=Box, QDialog=Dialog,
          QInputDialog=Input, QFileDialog=Files)
for extra in ("QtMultimedia", "QtMultimediaWidgets", "QtNetwork"):
    qt_module("PySide6." + extra)


# ---- libtorrent ----
class Flags:
    auto_managed, paused, upload_mode, sequential_download, super_seeding = 1, 2, 4, 8, 16


class Hashes:
    def __init__(self, key): self.key = key
    def get_best(self): return self.key


class Info:
    def __init__(self, path=None, data=None):
        try:
            if data is None:
                with open(path) as f:
                    data = json.load(f)
            self.d = data
        except ValueError as exc:
            raise RuntimeError(exc)

    def name(self): return self.d["name"]
    def info_hashes(self): return Hashes(self.d["hash"])
    def total_size(self): return sum(n for _, n in self.d["files"])
    def num_pieces(self): return 8

    def files(self):
        files = self.d["files"]
        return types.SimpleNamespace(num_files=lambda: len(files),
                                     file_path=lambda i: files[i][0],
                                     file_size=lambda i: files[i][1])


class Params:
    def __init__(self):
        self.ti, self.save_path, self.file_priorities, self.urls = None, "", [], []
        self.flags, self.info_hashes = Flags.auto_managed | Flags.paused, Hashes("")


class Err:
    def value(self): return 0
    def message(self): return ""


class save_resume_data_alert:
    def __init__(self, handle): self.handle = self.params = handle


class Handle:
    save_info_dict = 1

    def __init__(self, params, session):
        self.ti, self.save_path, self.session = params.ti, params.save_path, session
        self.key = (params.ti.info_hashes() if params.ti else params.info_hashes).get_best()
        self.flag, self.prio, self.urls = params.flags, list(params.file_priorities), list(params.urls)
        if self.flag & Flags.auto_managed:
            self.flag &= ~Flags.paused  # the queue starts it
        self.done = 0.0

    def status(self):
        total = self.ti.total_size() if self.ti else 0
        full = self.done >= 1
        return types.SimpleNamespace(
            name=self.ti.name() if self.ti else "magnet", flags=self.flag, state=5 if full else 3,
            progress=self.done, download_rate=100, upload_rate=10, num_peers=1, num_seeds=1,
            total_wanted=total, total_wanted_done=int(total * self.done), save_path=self.save_path,
            errc=Err(), has_metadata=self.ti is not None, is_seeding=full, is_finished=full,
            moving_storage=False, all_time_upload=total, all_time_download=total,
            pieces=[True, False])

    def pause(self): self.flag |= Flags.paused
    def resume(self): self.flag &= ~Flags.paused
    def flags(self): return self.flag
    def set_flags(self, f): self.flag |= f
    def unset_flags(self, f): self.flag &= ~f
    def is_valid(self): return True
    def info_hashes(self): return Hashes(self.key)
    def torrent_file(self): return self.ti
    def get_file_priorities(self): return self.prio
    def prioritize_files(self, levels): self.prio = list(levels)
    def file_priority(self, i, level):
        self.prio += [4] * (i + 1 - len(self.prio))
        self.prio[i] = level
    def save_resume_data(self, flags): self.session.alerts.append(save_resume_data_alert(self))
    def trackers(self): return [{"url": u, "tier": 0} for u in self.urls]
    def add_tracker(self, entry): self.urls.append(entry["url"])
    def replace_trackers(self, entries): self.urls = [e["url"] for e in entries]
    def get_peer_info(self): return []
    def rename_file(self, i, name): self.ti.d["files"][i][0] = name
    def move_storage(self, path, flags): self.save_path = path

    def nothing(self, *a): pass
    clear_error = connect_peer = force_recheck = force_reannounce = nothing
    queue_position_up = queue_position_down = set_download_limit = set_upload_limit = nothing


class Session:
    delete_files = 1

    def __init__(self, settings): self.settings, self.alerts, self.paused = dict(settings), [], False
    def wait_for_alert(self, ms): time.sleep(0.01)
    def pop_alerts(self):
        alerts, self.alerts = self.alerts, []
        return alerts
    def add_torrent(self, params): return Handle(params, self)
    def apply_settings(self, settings): self.settings.update(settings)
    def pause(self): self.paused = True
    def resume(self): self.paused = False
    def remove_torrent(self, handle, flags=0): pass
    def set_ip_filter(self, rules): self.rules = rules


def parse_magnet_uri(uri):
    found = re.match(r"magnet:\?.*btih:(\w+)", uri)
    if not found:
        raise RuntimeError("unsupported URL")
    params = Params()
    params.info_hashes = Hashes(found[1])
    return params


def write_resume_data_buf(handle):
    return json.dumps({"ti": handle.ti.d if handle.ti else None, "hash": handle.key,
                       "flags": handle.flag, "path": handle.save_path, "prio": handle.prio,
                       "urls": handle.urls}).encode()


def read_resume_data(data):
    d, params = json.loads(data), Params()
    params.ti = Info(data=d["ti"]) if d["ti"] else None
    params.info_hashes, params.flags = Hashes(d["hash"]), d["flags"]
    params.save_path, params.file_priorities, params.urls = d["path"], d["prio"], d["urls"]
    return params


class IpFilter:
    def __init__(self): self.rules = []
    def add_rule(self, first, last, flags): self.rules.append((first, last))


class Creator(Stub):
    def generate(self): return {}


lt = types.ModuleType("libtorrent")
lt.__dict__.update(
    torrent_flags=Flags, torrent_info=Info, add_torrent_params=Params, session=Session,
    torrent_handle=Handle, parse_magnet_uri=parse_magnet_uri, ip_filter=IpFilter,
    write_resume_data_buf=write_resume_data_buf, read_resume_data=read_resume_data,
    torrent_status=types.SimpleNamespace(downloading=3, seeding=5),
    alert=types.SimpleNamespace(category_t=types.SimpleNamespace(all_categories=1)),
    move_flags_t=types.SimpleNamespace(fail_if_exist=1), list_files=lambda path: [path],
    create_torrent=lambda files: Creator(), set_piece_hashes=lambda torrent, folder: None,
    bencode=lambda data: b"de")
sys.modules["libtorrent"] = lt


# ---- never touch the real Windows registry from a test ----
class _Key:
    def __enter__(self): return self
    def __exit__(self, *a): pass


def _missing(*a):
    raise OSError


def _ignore(*a):
    pass


sys.modules["winreg"] = types.SimpleNamespace(
    HKEY_CURRENT_USER=0, REG_SZ=1, CreateKey=lambda *a: _Key(), QueryValue=_missing,
    SetValueEx=_ignore, DeleteKey=_ignore, DeleteValue=_ignore)
