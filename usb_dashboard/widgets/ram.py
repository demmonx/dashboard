"""RAM card: memory in use, with the memory's speed in the title bar."""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.palette import TEXT
from usb_dashboard.utils.drawing import bar, card, fmt, maybe, rows

from .base import Widget

GIB = 1024 ** 3  # bytes in a gibibyte, what "GB" means on the screen


class Ram(Widget):
    """The percentage and the amount used, with a bar."""

    type = "ram"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.mts: int | None = None  # the speed, from the service (it does not change)
        self.used: float | None = None  # bytes; None while the service has no figure
        self.total: float | None = None

    def update(self) -> None:
        """Ask the metrics service for the memory in use, the total and the speed."""
        client = metrics_client.default()
        ram = (client.metrics() or {}).get("ram", {})
        self.used, self.total = ram.get("used"), ram.get("total")
        self.mts = client.system().get("ram_speed")

    def draw(self, draw) -> None:
        """Draw the card: the percentage, the amounts in GiB and a bar (dashes if unknown)."""
        width, height = self.size
        # Geometry, in the widget's own pixels: the card fills it; the text line
        # (baseline y=33) sits under the title; the bar (y=40) just below the text.
        # Margins of 8 px on the left and 9 on the right (width - 17 in all).
        card(draw, (0, 0, width - 1, height - 1), "RAM",
             maybe(self.mts, lambda v: f"{v} MT/s"))
        if not self.total or self.used is None:
            rows(draw, 8, 33, width - 17, (("—", "", TEXT),))
            return
        percent = self.used / self.total * 100
        rows(draw, 8, 33, width - 17, ((
            f"{percent:.0f}%",
            f"{fmt(self.used / GIB, 1)} / {self.total / GIB:.0f} GB", TEXT),))
        bar(draw, 8, 40, width - 17, percent)
