"""Network card: download and upload rates.

The rates are computed from psutil's byte counters, which count everything that
went through every network interface since boot. A rate is the difference
between two readings divided by the time between them.
"""

from __future__ import annotations

import time

import psutil

from usb_dashboard.palette import CYAN, SUCCESS, TEXT
from usb_dashboard.drawing import arrow, card, format_rate, get_font

from .base import Widget


class Network(Widget):
    """Download on the left (green arrow down), upload on the right (cyan arrow up)."""

    type = "network"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.down = 0.0  # bytes per second
        self.up = 0.0
        # The first reading, to compare the next one with.
        self._last_time = time.monotonic()
        self._last_io = psutil.net_io_counters()

    def update(self) -> None:
        """Work out the download and upload rates since the last call."""
        now = time.monotonic()
        # Never zero, to be safe against two updates in the same clock tick.
        elapsed = max(now - self._last_time, 1e-3)
        io = psutil.net_io_counters()
        self.down = (io.bytes_recv - self._last_io.bytes_recv) / elapsed
        self.up = (io.bytes_sent - self._last_io.bytes_sent) / elapsed
        self._last_time, self._last_io = now, io

    def draw(self, draw) -> None:
        """Draw the card with the two rates."""
        width, height = self.size
        card(draw, (0, 0, width - 1, height - 1), "NETWORK")
        font = get_font(18)
        # Each rate is an arrow followed by the value; the x positions are chosen
        # to split the card in two balanced halves.
        arrow(draw, 115, 11, False, SUCCESS)
        draw.text((131, 25), format_rate(self.down), font=font, fill=TEXT, anchor="ls")
        arrow(draw, 295, 11, True, CYAN)
        draw.text((311, 25), format_rate(self.up), font=font, fill=TEXT, anchor="ls")
