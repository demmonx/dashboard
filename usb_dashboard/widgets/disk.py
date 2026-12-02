"""Disk card: usage of a drive, and the system's read/write rates.

The space used comes from one drive (the "drive" option), asked to the metrics
service. The read and write rates are those of all the disks together: the
per-disk counters use physical disk names that cannot be matched reliably to a
drive letter, so the service reports the total.
"""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.utils.drawing import bar, card, format_rate, maybe, rows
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
        self.percent: float | None = None  # None if the drive or the service gives no figure
        self.read_rate: float | None = None  # bytes per second
        self.write_rate: float | None = None

    def update(self) -> None:
        """Ask the service for the drive's usage and the disks' rates."""
        client = metrics_client.default()
        self.percent = client.disk_percent(self.drive)
        io = (client.metrics() or {}).get("disk_io") or {}
        self.read_rate, self.write_rate = io.get("read"), io.get("write")

    def draw(self, draw) -> None:
        """Draw the card, or a notice if the drive cannot be read."""
        width, height = self.size
        # Same geometry as the RAM card, so that the two line up side by side:
        # title bar, a text line at y=33, a bar at y=40.
        card(draw, (0, 0, width - 1, height - 1), f"DISK {self.drive}",
             f"R {maybe(self.read_rate, format_rate)} · W {maybe(self.write_rate, format_rate)}")
        if self.percent is None:
            rows(draw, 8, 33, width - 17, (("Drive unavailable", "", MUTED),))
            return
        rows(draw, 8, 33, width - 17, ((f"{self.percent:.0f}% used", "", TEXT),))
        # The bar turns red above 90 %: the one value here that calls for action.
        bar(draw, 8, 40, width - 17, self.percent, ERROR if self.percent >= 90 else ACCENT)
