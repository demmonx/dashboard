"""RAM card: memory in use, with the memory's speed in the title bar."""

from __future__ import annotations

import psutil

from usb_dashboard.palette import TEXT
from usb_dashboard.sensors import ram_speed
from usb_dashboard.drawing import bar, card, fmt, maybe, rows

from .base import Widget

GIB = 1024 ** 3  # bytes in a gibibyte, what "GB" means on the screen


class Ram(Widget):
    """The percentage and the amount used, with a bar."""

    type = "ram"

    def __init__(self, options) -> None:
        super().__init__(options)
        # The speed never changes while the computer runs, and reading it is
        # slow (see sensors.ram_speed): do it once here, not at each refresh.
        self.mts = ram_speed()
        self.used = 0.0  # bytes
        self.total = 1.0  # not 0, so that draw() never divides by zero

    def update(self) -> None:
        """Read the memory in use and the total installed."""
        memory = psutil.virtual_memory()
        self.used, self.total = memory.used, memory.total

    def draw(self, draw) -> None:
        """Draw the card: the percentage, the amounts in GiB and a bar."""
        width, height = self.size
        percent = self.used / self.total * 100
        # Geometry, in the widget's own pixels: the card fills it; the text line
        # (baseline y=33) sits under the title; the bar (y=40) just below the text.
        # Margins of 8 px on the left and 9 on the right (width - 17 in all).
        card(draw, (0, 0, width - 1, height - 1), "RAM",
             maybe(self.mts, lambda v: f"{v} MT/s"))
        rows(draw, 8, 33, width - 17, ((
            f"{percent:.0f}%",
            f"{fmt(self.used / GIB, 1)} / {self.total / GIB:.0f} GB", TEXT),))
        bar(draw, 8, 40, width - 17, percent)
