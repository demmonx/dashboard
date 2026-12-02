"""Hardware readers for Linux: processor, temperatures, fans, NVIDIA card, RAM speed.

This is the Linux implementation of the "sensors" part (see platform_support.py);
the dispatcher is sensors.py. It is written for an X11 or any other desktop session,
and uses only what GNOME and KDE both come with, or the usual packages:

- /proc/cpuinfo: the processor's name (its "model name" line).
- psutil: the CPU usage and frequency (the Windows counters have no Linux equivalent).
- lm-sensors (`sensors -j`, package lm-sensors): the temperatures and fan speeds,
  as a JSON document. They reach the metrics service in the same name-based form
  that Afterburner's readings have ("CPU temperature", "GPU fan tach").
- The NVIDIA driver's library (libnvidia-ml.so.1): the same NVML calls as on Windows,
  loaded with ctypes.CDLL. Nothing is installed by this module.
- dmidecode (package dmidecode): the configured RAM speed. It needs root to read the
  memory table; without it dmidecode fails, and the speed is shown as unknown. Root
  is deliberately NOT asked for: a password prompt at each start would be worse than
  a missing figure.

MSI Afterburner and RivaTuner are Windows programs: read_afterburner returns {} and
read_rtss_fps returns None here, so the frame rate is not available on Linux.

Nothing here is verified on a real Linux machine by the tests: they feed the parsers
with fake outputs (a sample of /proc/cpuinfo, of `sensors -j`, of `dmidecode`) and
replace the libraries. The commands and the library names are the documented ones,
but they have not been run.
"""

from __future__ import annotations

import ctypes
import json
import re
import subprocess

import psutil

# Linux has no Windows counter paths: the list is empty, and PerfCounters ignores its
# arguments. Read by the dispatcher (sensors.py), which passes it on.
PERF_COUNTERS: tuple[str, ...] = ()

# Words removed from a processor's marketing name, so that it fits on the card (the
# same list as on Windows, plus the frequency that Linux puts in the name).
NOISE = ("AMD ", "Intel(R) Core(TM) ", "Intel ", "(R)", "(TM)", "Processor", "CPU")
CPU_CHIPS = ("coretemp", "k10temp", "zenpower")  # lm-sensors' drivers for the processor
GPU_CHIPS = ("amdgpu", "nouveau", "nvidia")  # lm-sensors' drivers for graphics cards
CPU_TEMPERATURE_LABELS = ("tctl", "tdie", "package", "cpu")  # the processor-wide sensor names


def shorten(name: str) -> str:
    """The processor name without its marketing words, e.g. "Ryzen 5 5600X".

    "@ 3.60GHz" is removed too (Intel puts the base frequency in the name), and so is
    the "-Core" count of AMD names.
    """
    name = re.sub(r"@\s*[\d.]+\s*GHz", "", name)
    for noise in NOISE:
        name = name.replace(noise, "")
    return " ".join(part for part in name.split() if not part.endswith("-Core"))


def parse_cpu_name(text: str) -> str:
    """The name from the text of /proc/cpuinfo, shortened; "CPU" when there is none."""
    for line in text.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "model name" and value.strip():
            return shorten(value.strip()) or "CPU"
    return "CPU"


def cpu_name() -> str:
    """Short CPU name, e.g. "Ryzen 5 5600X", read from /proc/cpuinfo."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as file:
            return parse_cpu_name(file.read())
    except OSError:
        return "CPU"


class PerfCounters:
    """CPU usage and performance, as the Windows counters give them, through psutil.

    The performance is the current frequency as a percentage of the maximum one (the
    Windows counter is relative to the base frequency; the maximum is the nearest
    figure Linux gives). Its arguments are accepted and ignored, like the counter paths
    of Windows, so that the dispatcher can call it the same way on both systems.
    """

    def __init__(self, *paths: str) -> None:
        # The first sample of a rate is meaningless: take it now, so that the first
        # read() compares with something.
        psutil.cpu_percent(interval=None)

    def read(self) -> list[float | None]:
        """(utility %, performance %), either may be None."""
        utility = psutil.cpu_percent(interval=None)
        frequency = psutil.cpu_freq()
        performance = None
        if frequency and frequency.max:
            performance = frequency.current / frequency.max * 100
        return [float(utility), performance]


# --- NVIDIA through NVML ---------------------------------------------------------
# The same calls and structures as sensors_windows.py: NVML's API is identical on
# both systems, only the library is loaded differently (CDLL here, WinDLL there).

class _NvmlUtilization(ctypes.Structure):
    """nvmlUtilization_t: the GPU's and the memory's busy percentages."""

    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlFanSpeedInfo(ctypes.Structure):
    """nvmlFanSpeedInfo_v1_t: the structure version, a fan index, and its speed in RPM."""

    _fields_ = [("version", ctypes.c_uint), ("fan", ctypes.c_uint), ("speed", ctypes.c_uint)]


class NvidiaGpu:
    """First NVIDIA GPU, read through the driver's NVML library (libnvidia-ml.so.1)."""

    def __init__(self, library: str = "libnvidia-ml.so.1") -> None:
        # The library ships with the NVIDIA driver; without it CDLL raises OSError,
        # which the caller uses to fall back on the lm-sensors readings.
        self._nvml = ctypes.CDLL(library)
        if self._nvml.nvmlInit_v2() != 0:
            raise OSError("NVML is not available")
        self._handle = ctypes.c_void_p()
        self._nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._handle))
        name = ctypes.create_string_buffer(96)
        self._nvml.nvmlDeviceGetName(self._handle, name, 96)
        self.name = name.value.decode(errors="replace").replace("NVIDIA GeForce ", "")

    def read(self) -> tuple[float | None, float | None, float | None]:
        """Return (usage %, graphics clock in MHz, temperature in °C); None for a failed one."""
        util, clock, temp = _NvmlUtilization(), ctypes.c_uint(), ctypes.c_uint()
        ok_util = self._nvml.nvmlDeviceGetUtilizationRates(self._handle, ctypes.byref(util)) == 0
        ok_clock = self._nvml.nvmlDeviceGetClockInfo(self._handle, 0, ctypes.byref(clock)) == 0
        ok_temp = self._nvml.nvmlDeviceGetTemperature(self._handle, 0, ctypes.byref(temp)) == 0
        return (util.gpu if ok_util else None, clock.value if ok_clock else None,
                temp.value if ok_temp else None)

    def fan_rpm(self) -> float | None:
        """The speed of the card's fastest fan in RPM, or None if the driver cannot say."""
        count = ctypes.c_uint()
        try:
            if self._nvml.nvmlDeviceGetNumFans(self._handle, ctypes.byref(count)) != 0 \
                    or count.value == 0:
                return None
            # NVML_STRUCT_VERSION(type, 1): the structure's size with the version in the top byte.
            version = ctypes.sizeof(_NvmlFanSpeedInfo) | (1 << 24)
            speeds = []
            for fan in range(count.value):
                info = _NvmlFanSpeedInfo(version, fan, 0)
                if self._nvml.nvmlDeviceGetFanSpeedRPM(self._handle, ctypes.byref(info)) == 0:
                    speeds.append(info.speed)
        except AttributeError:  # an old driver without the function
            return None
        return float(max(speeds)) if speeds else None


# --- Temperatures and fans through lm-sensors ------------------------------------

def run_sensors(runner=subprocess.run) -> dict | None:
    """The JSON document of `sensors -j`, or None when lm-sensors is missing or fails."""
    try:
        result = runner(["sensors", "-j"], capture_output=True, text=True, timeout=10)
        if result.returncode != 0:
            return None
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def parse_sensors(document: dict) -> dict[str, float]:
    """The readings by name, in the form of Afterburner's readings, from `sensors -j`.

    The document maps each chip (a driver and an address, e.g. "k10temp-pci-00c3") to
    its sensors: a temperature is "temp1_input" under the sensor's label, a fan speed
    "fan1_input". Produced names: "CPU temperature" (the processor-wide sensor of a CPU
    chip), "GPU temperature" (a graphics chip), and "<device> fan tach" for each fan
    (RPM), so that the usual name search of readings.find_reading finds them.
    """
    readings: dict[str, float] = {}
    for chip, sensors in document.items():
        if not isinstance(sensors, dict):
            continue
        driver = chip.split("-")[0].lower()
        for label, values in sensors.items():
            if not isinstance(values, dict):
                continue  # "Adapter" and other descriptive fields are strings
            temperature = next((value for key, value in values.items()
                                if key.startswith("temp") and key.endswith("_input")
                                and isinstance(value, (int, float))), None)
            if temperature is not None and driver in CPU_CHIPS:
                # The processor-wide sensor wins; the first temperature is the fallback
                # for chips that do not name it.
                if label.lower().startswith(CPU_TEMPERATURE_LABELS) or "CPU temperature" not in readings:
                    readings["CPU temperature"] = float(temperature)
            elif temperature is not None and driver in GPU_CHIPS:
                readings.setdefault("GPU temperature", float(temperature))
            for key, value in values.items():
                if key.startswith("fan") and key.endswith("_input") and isinstance(value, (int, float)):
                    device = "CPU" if driver in CPU_CHIPS else "GPU" if driver in GPU_CHIPS else driver
                    readings[f"{device} fan tach"] = max(readings.get(f"{device} fan tach", 0.0), float(value))
    return readings


def read_monitoring(runner=subprocess.run) -> dict[str, float]:
    """The lm-sensors readings by name; {} when lm-sensors is not installed or answers nothing."""
    document = run_sensors(runner)
    return parse_sensors(document) if document else {}


def read_afterburner() -> dict[str, float]:
    """MSI Afterburner does not exist on Linux: always {}."""
    return {}


def read_rtss_fps() -> float | None:
    """RivaTuner does not exist on Linux: always None (no frame rate)."""
    return None


# --- RAM speed through dmidecode -------------------------------------------------

def parse_memory_speed(text: str) -> int | None:
    """The configured speed in MT/s of the first memory module of `dmidecode -t memory`, or None.

    Older dmidecode versions print "Configured Clock Speed", newer ones "Configured
    Memory Speed"; "Unknown" (an empty slot) gives None.
    """
    match = re.search(r"Configured (?:Memory|Clock) Speed:\s*(\d+)\s*MT/s", text)
    return int(match.group(1)) if match else None


def ram_speed(runner=subprocess.run) -> int | None:
    """The RAM's configured speed in MT/s, or None (no dmidecode, or no root to read it)."""
    try:
        # Without root dmidecode exits with an error (it cannot open the DMI table):
        # the figure is then None, and nothing else is affected.
        result = runner(["dmidecode", "-t", "memory"], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_memory_speed(result.stdout) if result.returncode == 0 else None


# --- Disks and diagnostics -------------------------------------------------------

def drive_usage(drive: str) -> float:
    """Percent used of a mount point ("/", "/home"); OSError when it is not available.

    The configuration names drives as on Windows ("C:"); on Linux the mount point is
    the name to use there.
    """
    return psutil.disk_usage(drive).percent


def main() -> None:
    """Print the readings this module can give, to find out why a figure is missing.

        python -m usb_dashboard.sensors.dispatcher
    """
    print(f"Processor: {cpu_name()}")
    readings = read_monitoring()
    print("lm-sensors:")
    if readings:
        for name, value in sorted(readings.items()):
            print(f"  {name}: {value:g}")
    else:
        print("  not available (install lm-sensors and run sensors-detect)")
    try:
        gpu = NvidiaGpu()
    except OSError:
        print("NVIDIA driver (NVML): not available")
    else:
        usage, clock, temperature = gpu.read()
        print(f"NVIDIA driver (NVML): {gpu.name}: usage {usage} %, clock {clock} MHz, "
              f"temperature {temperature} C, fans {gpu.fan_rpm()} RPM")
    speed = ram_speed()
    print(f"RAM speed: {speed} MT/s" if speed else "RAM speed: unknown (dmidecode needs root)")


if __name__ == "__main__":
    main()
