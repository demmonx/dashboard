"""History graph: a curve of the last minutes of one figure (CPU, GPU, RAM, network).

The values are not read here: the metrics service records them all the time (see
usb_dashboard.api.history), so that the curve has no holes when its page was hidden.
This widget asks the service for them and only draws what it gets.
"""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.utils.drawing import card, format_rate, get_font, maybe
from usb_dashboard.palette import ACCENT, LINE, MUTED

from .base import Widget

# What the card's title says for each metric, and whether its values are a
# percentage (drawn on a fixed 0-100 scale) or a rate (scaled to its own peak).
TITLES = {"cpu": "CPU", "gpu": "GPU", "ram": "RAM",
          "net_down": "DOWNLOAD", "net_up": "UPLOAD"}
PERCENTAGES = {"cpu", "gpu", "ram"}
# The smallest top of the scale for rates: a quiet network (a few bytes per second)
# would otherwise fill the graph with noise magnified to full height.
MIN_RATE_SCALE = 10_000.0


def plot_points(values: list[float], left: int, top: int, width: int, height: int,
                maximum: float) -> list[tuple[int, int]]:
    """The pixel coordinates of a curve of `values` in the given rectangle.

    The newest value is at the right edge. With more values than pixels, values are
    taken at regular intervals; with fewer, the curve only covers the right part of
    the area (time flows from left to right, so missing history is on the left).
    """
    # Nothing to draw without values, and a maximum of zero would divide by zero
    # below: both give an empty curve, which draw() shows as "collecting data".
    if not values or maximum <= 0:
        return []
    # One point per pixel column at most: more points than pixels would only draw
    # over each other, and would make the line thick and noisy.
    count = min(len(values), width)
    step = len(values) / count
    # Take every `step`-th value. This keeps the shape of the curve but can skip a
    # one-sample spike; averaging would keep spikes but flatten them. For a quick
    # look at the trend, the plain pick is what people expect from a small graph.
    picked = [values[min(len(values) - 1, int(index * step))] for index in range(count)]
    start = left + width - count
    bottom = top + height - 1
    return [(start + index, bottom - round(min(max(value, 0.0), maximum) / maximum * (height - 1)))
            for index, value in enumerate(picked)]


class Graph(Widget):
    """A card with a curve, the figure's name and its latest value."""

    type = "graph"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.metric = str(options["metric"])
        # The option is in minutes (what people think in); the history works in
        # seconds, like the clock it is stamped with.
        self.seconds = int(options["minutes"]) * 60
        self._values: list[float] = []

    def update(self) -> None:
        """Ask the service for the recorded values of the window (none if it is unreachable)."""
        self._values = metrics_client.default().history(self.metric, self.seconds)

    def values(self) -> list[float]:
        """The values read by update(), oldest first."""
        return self._values

    def draw(self, draw) -> None:
        """Draw the card, the curve and, as subtitle, the latest value."""
        width, height = self.size
        values = self.values()
        latest = values[-1] if values else None
        # Two scales. A percentage always spans 0 to 100, so that two graphs of the same
        # metric can be compared at a glance. A rate has no natural top, so it is
        # scaled to its own peak in the window, never below MIN_RATE_SCALE.
        if self.metric in PERCENTAGES:
            maximum, text = 100.0, maybe(latest, lambda v: f"{v:.0f}%")
        else:
            maximum = max([MIN_RATE_SCALE, *values])
            text = maybe(latest, format_rate)
        # The latest value goes in the card's subtitle slot (top right), where the
        # eye looks for the "current" figure; the curve below shows how it got there.
        card(draw, (0, 0, width - 1, height - 1),
             f"{TITLES[self.metric]} · {self.seconds // 60} MIN", text)
        # The plot area: under the title bar, inside the card's margins.
        left, top, plot_width, plot_height = 8, 26, width - 17, height - 34
        draw.line((left, top + plot_height - 1, left + plot_width - 1, top + plot_height - 1),
                  fill=LINE)  # the baseline, so that an empty graph still shows its area
        points = plot_points(values, left, top, plot_width, plot_height, maximum)
        if len(points) > 1:
            draw.line(points, fill=ACCENT, width=2)
        elif not points:
            draw.text((left + plot_width // 2, top + plot_height // 2), "collecting data…",
                      font=get_font(12, "SemiCondensed"), fill=MUTED, anchor="mm")
        if self.metric not in PERCENTAGES and values:
            # A rate has no natural top: say what the top of the graph stands for.
            draw.text((left, top), f"max {format_rate(maximum)}",
                      font=get_font(11, "SemiCondensed"), fill=MUTED)
