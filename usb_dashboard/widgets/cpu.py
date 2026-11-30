"""CPU card: usage and frequency (performance counters), temperature (Afterburner).

Windows has no simple API for the CPU temperature, so it comes from MSI
Afterburner when that is running; without it, the temperature shows a dash. The
usage and frequency use the same counters as Task Manager, so the numbers match
what the user sees there.
"""

from __future__ import annotations

import psutil

from usb_dashboard.palette import MUTED, TEXT
from usb_dashboard.readings import cpu_temperature
from usb_dashboard.sensors import PerfCounters, read_afterburner
from usb_dashboard.drawing import fmt, maybe, processor_card, temp_color

from .base import Widget


def cpu_name() -> str:
    """Short CPU name, e.g. "Ryzen 5 5600X"."""
    import winreg

    try:
        # The name Windows shows in the system properties, e.g.
        # "AMD Ryzen 5 5600X 8-Core Processor".
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            name = winreg.QueryValueEx(key, "ProcessorNameString")[0]
    except OSError:
        return "CPU"
    # Drop the marketing noise so that the name fits in the card's header.
    for noise in ("AMD ", "Intel(R) Core(TM) ", "Intel ", "(R)", "(TM)",
                  "Processor", "CPU"):
        name = name.replace(noise, "")
    return " ".join(part for part in name.split() if not part.endswith("-Core"))


class Cpu(Widget):
    """A big usage figure and a bar, with frequency, temperature and thread count."""

    type = "cpu"

    def __init__(self, options) -> None:
        super().__init__(options)
        # "% Processor Utility" is the figure Task Manager shows (it accounts for
        # frequency scaling); "% Processor Performance" is the current frequency
        # as a percentage of the base one, from which the frequency is derived.
        self.counters = PerfCounters(
            r"\Processor Information(_Total)\% Processor Utility",
            r"\Processor Information(_Total)\% Processor Performance",
        )
        # The base (maximum) frequency in MHz, the reference for the performance
        # counter's percentage; 0 when psutil cannot tell, which disables the figure.
        frequency = psutil.cpu_freq()
        self.base_mhz = frequency.max if frequency else 0
        self.cpu_name = cpu_name()
        self.usage: float | None = None
        self.mhz: float | None = None
        self.temp: float | None = None

    def update(self) -> None:
        """Sample the usage and frequency counters and ask Afterburner for the temperature.

        Each value is None when its source gave nothing, and draw() shows a dash.
        """
        utility, performance = self.counters.read()
        # The utility counter can exceed 100 when the CPU boosts: show 100 at most.
        self.usage = min(utility, 100.0) if utility is not None else None
        self.mhz = (self.base_mhz * performance / 100
                    if performance is not None and self.base_mhz else None)
        # Looked up by the words of its name, not by one exact spelling: the program
        # calls it "CPU temperature" on some machines and "CPU1 temperature" on others.
        self.temp = cpu_temperature(read_afterburner())

    def draw(self, draw) -> None:
        """Draw the card from the values read by update()."""
        # Each line is paired with the option that shows it, so that disabling
        # one makes the following lines move up.
        lines = (
            ("show_frequency", ("FREQ.", maybe(self.mhz, lambda v: f"{fmt(v / 1000, 2)} GHz"), TEXT)),
            ("show_temperature", ("TEMP.", maybe(self.temp, lambda v: f"{v:.0f} °C"),
                                 temp_color(self.temp))),
            ("show_threads", ("THREADS", str(psutil.cpu_count()), MUTED)),
        )
        width, height = self.size
        # The whole widget is the card; processor_card() places the usage figure,
        # the bar and the rows inside it.
        processor_card(draw, (0, 0, width - 1, height - 1), "CPU", self.cpu_name,
                       self.usage, [line for field, line in lines if self.options[field]])
