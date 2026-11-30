"""GPU card: usage, clock, temperature and fans (NVML), FPS (RTSS).

NVIDIA's driver library (NVML) gives accurate readings without any extra
software. For other brands, the same values are taken from MSI Afterburner if it
is running. The FPS can only come from RivaTuner (RTSS), which hooks the games.
"""

from __future__ import annotations

from usb_dashboard.palette import MUTED, SUCCESS, TEXT
from usb_dashboard.readings import find_reading
from usb_dashboard.sensors import NvidiaGpu, read_afterburner, read_rtss_fps
from usb_dashboard.drawing import fmt, maybe, processor_card, temp_color

from .base import Widget


class Gpu(Widget):
    """Same layout as the CPU card, with the fan and the frames per second as extra lines."""

    type = "gpu"

    def __init__(self, options) -> None:
        super().__init__(options)
        try:
            self.nvidia: NvidiaGpu | None = NvidiaGpu()
        except OSError:
            # No NVIDIA driver: update() falls back on Afterburner.
            self.nvidia = None
        # The model name for the card's title; a generic word when it is unknown.
        self.gpu_name = self.nvidia.name if self.nvidia else "GPU"
        self.usage: float | None = None
        self.mhz: float | None = None
        self.temp: float | None = None
        self.fps: float | None = None
        # The fastest fan, in RPM. 0 is a real answer: most cards stop their fans at low
        # load and temperature ("zero-fan mode"), which is not a fault.
        self.fan: float | None = None

    def update(self) -> None:
        """Read the GPU's figures (NVML, or Afterburner) and the frame rate (RTSS)."""
        afterburner = read_afterburner()
        # RTSS knows which game is in the foreground; Afterburner's own counter is
        # the fallback when RTSS is not running. "or" also skips a reading of 0.
        self.fps = read_rtss_fps() or afterburner.get("Framerate")
        if self.nvidia:
            self.usage, self.mhz, self.temp = self.nvidia.read()
            self.fan = self.nvidia.fan_rpm()
        else:  # fall back on Afterburner for other GPUs
            self.usage = afterburner.get("GPU usage")
            self.mhz = afterburner.get("Core clock")
            self.temp = afterburner.get("GPU temperature")
            # Afterburner's tachometer is in RPM; its "fan speed" is a percentage.
            self.fan = find_reading(afterburner, ["fan", "tach"], exclude=["cpu"])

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
