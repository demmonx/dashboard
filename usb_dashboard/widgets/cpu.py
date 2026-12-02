"""CPU card: usage and frequency, temperature, thread count.

The figures come from the metrics service (see metrics.py): the usage and frequency
use the same counters as Task Manager, and the temperature comes from MSI Afterburner
when that is running. Without them, the line shows a dash.
"""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.palette import MUTED, TEXT
from usb_dashboard.utils.drawing import fmt, maybe, processor_card, temp_color

from .base import Widget


class Cpu(Widget):
    """A big usage figure and a bar, with frequency, temperature and thread count."""

    type = "cpu"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.cpu_name = "CPU"  # replaced by the service's name once it answers
        self.threads: int | None = None
        self.usage: float | None = None
        self.mhz: float | None = None
        self.temp: float | None = None

    def update(self) -> None:
        """Ask the metrics service for the usage, frequency, temperature and names.

        Each value is None when the service has no value for it, and draw() shows a dash.
        """
        client = metrics_client.default()
        cpu = (client.metrics() or {}).get("cpu", {})
        self.usage, self.mhz, self.temp = cpu.get("usage"), cpu.get("mhz"), cpu.get("temperature")
        system = client.system()
        self.cpu_name = system.get("cpu_name") or self.cpu_name
        self.threads = system.get("cpu_threads")

    def draw(self, draw) -> None:
        """Draw the card from the values read by update()."""
        # Each line is paired with the option that shows it, so that disabling
        # one makes the following lines move up.
        lines = (
            ("show_frequency", ("FREQ.", maybe(self.mhz, lambda v: f"{fmt(v / 1000, 2)} GHz"), TEXT)),
            ("show_temperature", ("TEMP.", maybe(self.temp, lambda v: f"{v:.0f} °C"),
                                 temp_color(self.temp))),
            ("show_threads", ("THREADS", maybe(self.threads, str), MUTED)),
        )
        width, height = self.size
        # The whole widget is the card; processor_card() places the usage figure,
        # the bar and the rows inside it.
        processor_card(draw, (0, 0, width - 1, height - 1), "CPU", self.cpu_name,
                       self.usage, [line for field, line in lines if self.options[field]])
