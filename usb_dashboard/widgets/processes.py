"""Top processes: the programs that use the most processor time or memory.

The ranking is made by the metrics service (see metrics.top_processes), which groups
the processes by name: a web browser runs dozens of processes, and what the user
wants to know is "the browser uses 30 %", not one line per tab.
"""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.utils.drawing import bar, card, fit, format_size, get_font
from usb_dashboard.palette import CYAN, MUTED, TEXT

from .base import Widget


class Processes(Widget):
    """One line per program: its name, its share as a bar, and the figure."""

    type = "processes"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.sort_by = str(options["sort_by"])
        self.count = int(options["count"])
        # Empty until the first update: draw() shows a hint rather than a blank card.
        self.rows: list[tuple[str, float]] = []

    def update(self) -> None:
        """Ask the service for the largest programs, in the order the option asks."""
        processes = (metrics_client.default().metrics() or {}).get("processes", {})
        self.rows = [(name, value) for name, value in
                     processes.get(self.sort_by, [])[:self.count]]

    def draw(self, draw) -> None:
        """Draw the card and one row per program."""
        width, height = self.size
        title = "TOP CPU" if self.sort_by == "cpu" else "TOP MEMORY"
        card(draw, (0, 0, width - 1, height - 1), title)
        name_font, value_font = get_font(13, "SemiCondensed"), get_font(14)
        # The bars are relative to the busiest program, so that differences show
        # even when the machine is nearly idle.
        # `or 1.0` at the end: if every value is zero (an idle machine) the division
        # below would fail; with 1.0 every bar is simply empty.
        largest = max([value for _, value in self.rows] or [0]) or 1.0
        for index, (name, value) in enumerate(self.rows):
            y = 38 + index * 18  # baseline of the row
            text = f"{value:.0f}%" if self.sort_by == "cpu" else format_size(value)
            draw.text((8, y), fit(draw, name, name_font, 110), font=name_font,
                      fill=TEXT, anchor="ls")
            draw.text((width - 9, y), text, font=value_font, fill=TEXT, anchor="rs")
            bar(draw, 122, y - 7, 50, value / largest * 100, CYAN, height=4)
        if not self.rows:
            draw.text((8, 38), "reading processes…", font=name_font, fill=MUTED, anchor="ls")
