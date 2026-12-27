"""Wraps the libtorrent session: creation, global settings, and the
alert pump that turns libtorrent's async notifications into events on
our own EventBus.
"""
import threading

try:
    import libtorrent as lt
except ImportError as exc:
    raise ImportError(
        "The 'libtorrent' package is required. Install it with "
        "'pip install libtorrent' (see README.md if that doesn't find "
        "a wheel for your platform)."
    ) from exc

from .events import EventBus


def _all_alert_categories():
    # The exact location of this constant has moved between
    # libtorrent releases; fall back to "enable everything" if we
    # can't find it under either known spelling.
    alert_ns = getattr(lt, "alert", None)
    value = getattr(alert_ns, "all_categories", None)
    if value is None:
        category_t = getattr(alert_ns, "category_t", None)
        value = getattr(category_t, "all_categories", None)
    return value if value is not None else 0xFFFFFFFF


DEFAULT_SETTINGS = {
    "listen_interfaces": "0.0.0.0:6881,[::]:6881",
    "enable_dht": True,
    "enable_lsd": True,
    "enable_upnp": True,
    "enable_natpmp": True,
    "alert_mask": _all_alert_categories(),
}


class SessionManager:
    """Owns the single libtorrent session for the app and runs a
    background thread that drains its alert queue, publishing what it
    finds on `self.events` (see events.py).
    """

    def __init__(self, settings: dict | None = None, poll_interval: float = 1.0):
        merged = dict(DEFAULT_SETTINGS)
        if settings:
            merged.update(settings)
        self.session = lt.session(merged)
        self.events = EventBus()
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="alert-pump", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.session.wait_for_alert(int(self.poll_interval * 1000))
            for alert in self.session.pop_alerts():
                self._handle_alert(alert)
            self.events.publish("tick")

    def _handle_alert(self, alert) -> None:
        name = type(alert).__name__
        self.events.publish("alert", category=name, alert=alert)
        if name == "torrent_finished_alert":
            self.events.publish("torrent_finished", handle=alert.handle)
        elif name == "torrent_error_alert":
            self.events.publish("torrent_error", handle=alert.handle, message=alert.error.message())
        elif name == "metadata_received_alert":
            self.events.publish("metadata_received", handle=alert.handle)
        elif name == "save_resume_data_alert":
            self.events.publish("resume_data_ready", handle=alert.handle, params=alert.params)

    def shutdown(self, timeout: float = 5.0) -> None:
        """Stop the alert-pump thread. Saving per-torrent resume data
        on exit is added in the persistence stage — this only stops
        our own background thread cleanly.
        """
        self._stop.set()
        self._thread.join(timeout=timeout)
