"""Which page of the dashboard is shown, and how to change it from any thread.

The dashboard can have several pages, each one a full screen of widgets. The
daemon shows one at a time. The page is changed by keyboard shortcuts, which are
received in another thread (see hotkey_listener.py), while the daemon's main
thread draws and sends the screen. PageSwitcher is the meeting point between the
two: the shortcut thread asks for a change, and the main thread notices it.

It also lets the main thread sleep between two refreshes without ignoring the
shortcuts: wait() returns as soon as the page changes, so that a key press is
answered immediately instead of at the next refresh.
"""

from __future__ import annotations

import threading


class PageSwitcher:
    """The current page number, with thread-safe changes and a wake-up signal."""

    def __init__(self, count: int, start: int = 0) -> None:
        if count < 1:
            raise ValueError("there must be at least one page")
        self.count = count
        # A lock, because the shortcut thread and the main thread both use it and
        # "read, compute, write" is not atomic in Python.
        self._lock = threading.Lock()
        self._index = start % count
        # Set when the page changes; the main thread waits on it.
        self._changed = threading.Event()

    @property
    def index(self) -> int:
        """The current page, counted from 0."""
        with self._lock:
            return self._index

    def go(self, index: int) -> None:
        """Show a page (an index out of range is ignored, not an error).

        A shortcut can name a page that was removed from the configuration in the
        meantime; ignoring it is better than crashing the key-listening thread.
        """
        if not 0 <= index < self.count:
            return
        with self._lock:
            if index == self._index:
                return  # nothing changes: do not wake the main thread for nothing
            self._index = index
        self._changed.set()

    def next(self) -> None:
        """Show the following page, wrapping around after the last one."""
        self.go((self.index + 1) % self.count)

    def previous(self) -> None:
        """Show the preceding page, wrapping around before the first one."""
        self.go((self.index - 1) % self.count)

    def wait(self, timeout: float) -> bool:
        """Sleep up to `timeout` seconds, or until the page changes.

        Returns True if the page changed (during or just before the wait).
        """
        changed = self._changed.wait(timeout)
        self._changed.clear()
        return changed
