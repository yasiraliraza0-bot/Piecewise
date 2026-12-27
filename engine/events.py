"""A minimal, framework-agnostic publish/subscribe event bus.

The engine publishes plain events here (see session.py). The UI layer
will subscribe and re-emit them as Qt signals once the GUI lands.
Keeping the engine free of any Qt import means it can be driven
headlessly, tested without a display, or paired with a different UI
toolkit later.
"""
import logging
from collections import defaultdict
from threading import Lock


class EventBus:
    def __init__(self):
        self._subscribers = defaultdict(list)
        self._lock = Lock()

    def subscribe(self, event_name, callback):
        with self._lock:
            self._subscribers[event_name].append(callback)

    def unsubscribe(self, event_name, callback):
        with self._lock:
            if callback in self._subscribers[event_name]:
                self._subscribers[event_name].remove(callback)

    def publish(self, event_name, **payload):
        # Snapshot the subscriber list so a callback can unsubscribe
        # itself mid-dispatch without mutating what we're iterating.
        with self._lock:
            subscribers = list(self._subscribers[event_name])
        for callback in subscribers:
            try:
                callback(**payload)
            except Exception:  # must not stop the alert thread
                logging.exception("Handler for %s failed", event_name)
