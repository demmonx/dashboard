"""The hardware readers of the metrics service, for whichever system runs the program.

This module is the shared dispatcher of the "sensors" part (see platform_support.py):
it holds the wiring that is the same everywhere (the memory, the network, the disks,
the addresses) and calls, for each hardware reading, the implementation of the
running system: sensors_windows.py (performance counters, NVIDIA through nvml.dll,
MSI Afterburner, RivaTuner, PowerShell) or sensors_linux.py (/proc, lm-sensors,
NVIDIA through libnvidia-ml, dmidecode).

The per-system module is imported only when it is first used, so the Windows
modules are never loaded on Linux and the reverse.

Nothing here knows about the screen or about drawing.
"""

from __future__ import annotations

import socket

import psutil

from dashboard.api import metrics
from dashboard.utils import platform_support


def _sensors():
    """The sensors module of the running system (imported on first use)."""
    return platform_support.backend("sensors")


# The functions below forward to the running system's module. They keep the names that
# the rest of the program and the tests use, whichever system is in charge.


def PerfCounters(*paths: str):
    """The CPU counters reader: the Windows counter paths, ignored on Linux (see sensors_linux)."""
    return _sensors().PerfCounters(*paths)


def NvidiaGpu():
    """The first NVIDIA card, opened through the driver's library; OSError without one."""
    return _sensors().NvidiaGpu()


def read_afterburner() -> dict[str, float]:
    """MSI Afterburner's readings (Windows only); {} elsewhere."""
    return _sensors().read_afterburner()


def read_rtss_fps() -> float | None:
    """The frame rate measured by RivaTuner (Windows only); None elsewhere."""
    return _sensors().read_rtss_fps()


def read_monitoring() -> dict[str, float]:
    """The monitoring readings by name, e.g. {"CPU temperature": 61.0}, for this system."""
    return _sensors().read_monitoring()


def ram_speed() -> int | None:
    """The RAM's configured speed in MT/s, or None (asked once, at start-up)."""
    return _sensors().ram_speed()


def cpu_name() -> str:
    """Short CPU name, e.g. "Ryzen 5 5600X"."""
    return _sensors().cpu_name()


def drive_usage(drive: str) -> float:
    """Percent used of a drive, as the configuration names it; OSError when not available."""
    return _sensors().drive_usage(drive)


def default_readers() -> metrics.Readers:
    """The readers of the metrics service, wired to the sources of the running system.

    This is the only place that connects the hardware to the collector. The NVIDIA
    card is opened once here, as the service starts.
    """
    module = _sensors()
    perf = PerfCounters(*module.PERF_COUNTERS)
    try:
        nvidia = NvidiaGpu()
    except OSError:
        nvidia = None  # no NVIDIA driver: the GPU figures come from the monitoring readings

    def nvidia_figures():
        """(usage, clock, temperature, fan RPM) of the NVIDIA card, or None without one."""
        if nvidia is None:
            return None
        usage, clock, temperature = nvidia.read()
        return usage, clock, temperature, nvidia.fan_rpm()

    def memory():
        """(used, total, percent) of the RAM."""
        figures = psutil.virtual_memory()
        return figures.used, figures.total, figures.percent

    def network():
        """(bytes received, bytes sent) since boot."""
        counters = psutil.net_io_counters()
        return counters.bytes_recv, counters.bytes_sent

    def disk():
        """(bytes read, bytes written) since boot, or None without disk statistics."""
        counters = psutil.disk_io_counters()
        return None if counters is None else (counters.read_bytes, counters.write_bytes)

    def static() -> dict:
        """The facts that do not change: names, base frequency, RAM speed (slow)."""
        frequency = psutil.cpu_freq()
        return {"cpu_name": cpu_name(), "cpu_threads": psutil.cpu_count(),
                "cpu_base_mhz": frequency.max if frequency else None,
                "gpu_name": nvidia.name if nvidia else None, "ram_speed": ram_speed()}

    def audio() -> list[tuple[str, str, float | None, bool]]:
        """The default output and input devices, as the audio implementation gives them."""
        # Looked up at each call, not at start-up: the audio module is imported only
        # when the figures are first asked for, and its implementation is replaceable.
        return platform_support.backend("audio").audio_devices()

    def address() -> str | None:
        """This computer's IPv4 address on the local network, from the interfaces that are up."""
        stats = psutil.net_if_stats()
        found = []
        for name, addresses in psutil.net_if_addrs().items():
            if name in stats and not stats[name].isup:
                continue
            found += [item.address for item in addresses if item.family == socket.AF_INET]
        return metrics.pick_address(found)

    # The system's own fast reader of the programs when it has one (Windows, see
    # process_table.py); psutil's otherwise, which is already quick on Linux.
    processes = getattr(module, "process_reader", lambda: None)() or metrics.read_processes

    return metrics.Readers(
        perf=perf.read, afterburner=read_monitoring, rtss_fps=read_rtss_fps,
        nvidia=nvidia_figures, memory=memory, network=network, disk=disk,
        processes=processes, drive_usage=drive_usage, static=static,
        address=address, audio=audio)


def main() -> None:
    """Print every reading the machine offers (the diagnostics of the running system).

        python -m dashboard.sensors.dispatcher
    """
    _sensors().main()


if __name__ == "__main__":
    main()
