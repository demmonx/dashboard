"""GPU card: usage, clock, temperature and fans, FPS.

The figures come from the metrics service (see metrics.py), which reads the NVIDIA
driver (NVML) when there is one, and MSI Afterburner otherwise. The frame rate
comes from RivaTuner (RTSS), which hooks the games.
"""

from __future__ import annotations

from usb_dashboard.api import metrics_client
from usb_dashboard.palette import MUTED, SUCCESS, TEXT
from usb_dashboard.utils.drawing import fmt, maybe, processor_card, temp_color

from .base import Widget


class Gpu(Widget):
    """Same layout as the CPU card, with the fan and the frames per second as extra lines."""

    type = "gpu"

    def __init__(self, options) -> None:
        super().__init__(options)
        # The model name for the card's title; a generic word until the service says.
        self.gpu_name = "GPU"
        self.usage: float | None = None
        self.mhz: float | None = None
        self.temp: float | None = None
        self.fps: float | None = None
        # The fastest fan, in RPM. 0 is a real answer: most cards stop their fans at low
        # load and temperature ("zero-fan mode"), which is not a fault.
        self.fan: float | None = None

    def update(self) -> None:
        """Ask the metrics service for the GPU's figures and its name."""
        client = metrics_client.default()
        gpu = (client.metrics() or {}).get("gpu", {})
        self.usage, self.mhz = gpu.get("usage"), gpu.get("mhz")
        self.temp, self.fan, self.fps = gpu.get("temperature"), gpu.get("fan"), gpu.get("fps")
        self.gpu_name = client.system().get("gpu_name") or "GPU"

    def draw(self, draw) -> None:
        """Draw the card from the values read by update()."""
        # Each line is paired with the option that shows it (see Cpu.draw).
        lines = (
            ("show_frequency", ("FREQ.", maybe(self.mhz, lambda v: f"{fmt(v / 1000, 2)} GHz"), TEXT)),
            ("show_temperature", ("TEMP.", maybe(self.temp, lambda v: f"{v:.0f} °C"),
                                 temp_color(self.temp))),
            ("show_fan", ("FAN", maybe(self.fan, lambda v: f"{v:,.0f} RPM"), TEXT)),
            # Green only while a game is being measured; grey otherwise.
            ("show_fps", ("FPS", maybe(self.fps, lambda v: f"{v:.0f}"),
                         SUCCESS if self.fps else MUTED)),
        )
        width, height = self.size
        # Same card as the CPU, so that the two sit side by side with equal looks.
        processor_card(draw, (0, 0, width - 1, height - 1), "GPU", self.gpu_name,
                       self.usage, [line for field, line in lines if self.options[field]])
