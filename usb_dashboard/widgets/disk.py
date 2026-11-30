"""Disk card: usage of a drive, and the system's read/write rates.

The space used comes from one drive (the "drive" option), but the read and write
rates are those of all the disks together: psutil's per-disk counters use
physical disk names that cannot be matched reliably to a drive letter.
"""

from __future__ import annotations

import time

import psutil

from usb_dashboard.drawing import bar, card, format_rate, rows
from usb_dashboard.palette import ACCENT, ERROR, MUTED, TEXT

from .base import Widget


class Disk(Widget):
    """How full a drive is, with the data rates in the title bar."""

    type = "disk"

    def __init__(self, options) -> None:
        super().__init__(options)
        # "d", "D:" and "D:\" all mean the same drive.
        letter = str(options["drive"]).strip()[0].upper()
        self.drive = f"{letter}:"
        self.percent: float | None = 0.0  # None if the drive is not available
        self.read_rate = 0.0  # bytes per second
        self.write_rate = 0.0
        # The counters only count bytes since boot; a rate is the difference
        # between two readings divided by the time between them.
        self._last_time = time.monotonic()
        self._last_io = psutil.disk_io_counters()

    def update(self) -> None:
        """Read the drive's usage and work out the data rates since the last call."""
        now = time.monotonic()
        # Never zero, to be safe against two updates in the same clock tick.
        elapsed = max(now - self._last_time, 1e-3)
        io = psutil.disk_io_counters()
        try:
            self.percent = psutil.disk_usage(self.drive + "\\").percent
        except OSError:
            # An unplugged USB drive, for instance: say so instead of crashing.
            self.percent = None
        # disk_io_counters() returns None on machines without disk statistics.
        if io and self._last_io:
            self.read_rate = (io.read_bytes - self._last_io.read_bytes) / elapsed
            self.write_rate = (io.write_bytes - self._last_io.write_bytes) / elapsed
        self._last_time, self._last_io = now, io

    def draw(self, draw) -> None:
        """Draw the card, or a notice if the drive cannot be read."""
        width, height = self.size
        # Same geometry as the RAM card, so that the two line up side by side:
        # title bar, a text line at y=33, a bar at y=40.
        card(draw, (0, 0, width - 1, height - 1), f"DISK {self.drive}",
             f"R {format_rate(self.read_rate)} · W {format_rate(self.write_rate)}")
        if self.percent is None:
            rows(draw, 8, 33, width - 17, (("Drive unavailable", "", MUTED),))
            return
        rows(draw, 8, 33, width - 17, ((f"{self.percent:.0f}% used", "", TEXT),))
        # The bar turns red above 90 %: the one value here that calls for action.
        bar(draw, 8, 40, width - 17, self.percent, ERROR if self.percent >= 90 else ACCENT)
