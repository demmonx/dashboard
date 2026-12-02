"""Network card: download and upload rates, from the metrics service."""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.utils.drawing import arrow, card, format_rate, get_font, maybe
from usb_dashboard.palette import CYAN, SUCCESS, TEXT

from .base import Widget


class Network(Widget):
    """Download on the left (green arrow down), upload on the right (cyan arrow up)."""

    type = "network"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.down: float | None = None  # bytes per second
        self.up: float | None = None
        self.address: str | None = None  # this computer's address, shown in the title bar

    def update(self) -> None:
        """Ask the metrics service for the download and upload rates."""
        network = (metrics_client.default().metrics() or {}).get("network", {})
        self.down, self.up = network.get("down"), network.get("up")
        self.address = network.get("address")

    def draw(self, draw) -> None:
        """Draw the card with the two rates."""
        width, height = self.size
        card(draw, (0, 0, width - 1, height - 1), "NETWORK", self.address or "")
        font = get_font(18)
        # Each rate is an arrow followed by the value; the x positions are chosen
        # to split the card in two balanced halves.
        arrow(draw, 115, 11, False, SUCCESS)
        draw.text((131, 25), maybe(self.down, format_rate), font=font, fill=TEXT, anchor="ls")
        arrow(draw, 295, 11, True, CYAN)
        draw.text((311, 25), maybe(self.up, format_rate), font=font, fill=TEXT, anchor="ls")
