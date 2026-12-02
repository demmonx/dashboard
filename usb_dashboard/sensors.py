"""Low-level readers for Windows hardware data, used by the metrics service.

- Performance counters (PDH): CPU usage and frequency, like Task Manager.
- NVML (nvml.dll, NVIDIA driver): GPU usage, clock and temperature.
- MSI Afterburner's shared memory: CPU temperature, and FPS as a fallback.
- RivaTuner Statistics Server (RTSS) shared memory: FPS.
- The default audio devices, through pycaw (Windows Core Audio), see widgets/audio.py.

Nothing here knows about the screen or about drawing.

Why ctypes and not a library: each source is a Windows DLL or a shared-memory
block with a documented binary layout, and a ctypes wrapper of a few lines is
lighter than a dependency that would also pull in sources we do not use. The
price is that the code below mirrors C structures byte for byte, so the offsets
and sizes are commented: they come from the tools' SDK headers and must not be
changed without checking them.

This module cannot be unit tested without the real hardware, which is why it is
left out of the coverage measurement (see .coveragerc). The logic that uses its
results lives in metrics.py, which is tested with fake readings.
"""

from __future__ import annotations

import ctypes
import socket
import subprocess
from ctypes import wintypes

import psutil

from usb_dashboard import metrics


class _PdhValue(ctypes.Structure):
    """PDH_FMT_COUNTERVALUE: a status code, then the value as a double."""

    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


# The readers are deliberately small functions and classes with no state shared
# between them, so that one source failing (no Afterburner, no NVIDIA card) never
# affects the others: each caller handles "no data" for its own source.


class PerfCounters:
    """Windows performance counters (the ones Task Manager uses).

    Several counters are read together, in one query, so that their values refer
    to the same instant.
    """

    # PDH_FMT_DOUBLE: ask for the value as a floating point number.
    _FMT_DOUBLE = 0x200

    def __init__(self, *paths: str) -> None:
        self._pdh = ctypes.WinDLL("pdh")
        self._query = wintypes.HANDLE()
        self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query))
        self._counters = []
        for path in paths:
            counter = wintypes.HANDLE()
            # The "English" variant: counter names are translated on other
            # languages of Windows, which would break the paths.
            self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(counter))
            self._counters.append(counter)
        # Rates (like usage) are computed between two samples, so take a first one
        # now; the first read() then has something to compare with.
        self._pdh.PdhCollectQueryData(self._query)

    def read(self) -> list[float | None]:
        """Sample the counters; None for a counter that gave no valid value."""
        self._pdh.PdhCollectQueryData(self._query)
        values = []
        for counter in self._counters:
            result = _PdhValue()
            status = self._pdh.PdhGetFormattedCounterValue(
                counter, self._FMT_DOUBLE, None, ctypes.byref(result)
            )
            # Status 0 is success; anything else means the value is not usable.
            values.append(result.value if status == 0 else None)
        return values


class _NvmlUtilization(ctypes.Structure):
    """nvmlUtilization_t: the GPU's and the memory's busy percentages."""

    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlFanSpeedInfo(ctypes.Structure):
    """nvmlFanSpeedInfo_v1_t: the structure version, a fan index, and its speed in RPM."""

    _fields_ = [("version", ctypes.c_uint), ("fan", ctypes.c_uint), ("speed", ctypes.c_uint)]


class NvidiaGpu:
    """First NVIDIA GPU, read through the driver's NVML library."""

    def __init__(self) -> None:
        # nvml.dll ships with the NVIDIA driver; loading fails with OSError when
        # there is none, which the caller uses to fall back on Afterburner.
        self._nvml = ctypes.WinDLL("nvml.dll")
        if self._nvml.nvmlInit_v2() != 0:
            raise OSError("NVML is not available")
        self._handle = ctypes.c_void_p()
        self._nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._handle))
        name = ctypes.create_string_buffer(96)
        self._nvml.nvmlDeviceGetName(self._handle, name, 96)
        # "NVIDIA GeForce RTX 4070" is too long for the screen: keep the model.
        self.name = name.value.decode(errors="replace").replace("NVIDIA GeForce ", "")

    def read(self) -> tuple[float | None, float | None, float | None]:
        """Return (usage %, graphics clock in MHz, temperature in °C)."""
        util, clock, temp = _NvmlUtilization(), ctypes.c_uint(), ctypes.c_uint()
        # Each call returns 0 on success; a failed one gives None for that value
        # only, so that one unsupported reading does not blank the others.
        ok_util = self._nvml.nvmlDeviceGetUtilizationRates(self._handle, ctypes.byref(util)) == 0
        # The second argument selects the clock domain: 0 is the graphics clock.
        ok_clock = self._nvml.nvmlDeviceGetClockInfo(self._handle, 0, ctypes.byref(clock)) == 0
        # The second argument selects the sensor: 0 is the GPU die.
        ok_temp = self._nvml.nvmlDeviceGetTemperature(self._handle, 0, ctypes.byref(temp)) == 0
        return (util.gpu if ok_util else None, clock.value if ok_clock else None,
                temp.value if ok_temp else None)

    def fan_rpm(self) -> float | None:
        """The speed of the card's fastest fan in RPM, or None if unknown."""
        return _fan_rpm(self._nvml, self._handle)


def _fan_rpm(nvml, handle) -> float | None:
    """The speed in RPM of the fastest fan of a card, or None if the driver cannot say.

    Recent drivers can report the real speed of each fan in revolutions per minute.
    It reads 0 while the fans are stopped, which many cards do at low load and low
    temperature ("zero-fan mode"): that is a true answer, not a failure.
    """
    count = ctypes.c_uint()
    # An old driver does not have the function at all: ctypes raises AttributeError
    # when it is looked up, and any non-zero status means "not supported".
    try:
        if nvml.nvmlDeviceGetNumFans(handle, ctypes.byref(count)) != 0 or count.value == 0:
            return None
        # NVML_STRUCT_VERSION(type, 1): the structure's size, with the version number
        # in the top byte. The driver refuses a structure whose version it does not know.
        version = ctypes.sizeof(_NvmlFanSpeedInfo) | (1 << 24)
        speeds = []
        for fan in range(count.value):
            info = _NvmlFanSpeedInfo(version, fan, 0)
            if nvml.nvmlDeviceGetFanSpeedRPM(handle, ctypes.byref(info)) == 0:
                speeds.append(info.speed)
    except AttributeError:
        return None
    return float(max(speeds)) if speeds else None


def read_afterburner() -> dict[str, float]:
    """Read MSI Afterburner's monitoring values, e.g. {"CPU temperature": 61.0}.

    Returns an empty dictionary when Afterburner is not running.

    Afterburner publishes its readings in a named shared-memory block
    ("MAHMSharedMemory"): a 20-byte header (signature, version, header size,
    number of entries, entry size) followed by fixed-size entries. Only the name
    (first 260 bytes) and the current value (a float at offset 1300) are used.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # ctypes assumes int for return values and arguments; pointers and handles
    # must be declared, or they are truncated to 32 bits on 64-bit Windows.
    kernel32.OpenFileMappingW.restype = wintypes.HANDLE
    kernel32.MapViewOfFile.restype = ctypes.c_void_p
    kernel32.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD,
                                       wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
    kernel32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    file_map_read = 4  # FILE_MAP_READ: read-only access, we never write to it
    mapping = kernel32.OpenFileMappingW(file_map_read, False, "MAHMSharedMemory")
    if not mapping:
        return {}  # Afterburner is not running
    values: dict[str, float] = {}
    # try/finally pairs: the view and the mapping must be released whatever
    # happens, or a long-running daemon would leak handles.
    try:
        view = kernel32.MapViewOfFile(mapping, file_map_read, 0, 0, 0)
        if not view:
            return {}
        try:
            header = ctypes.string_at(view, 20)
            # Five little-endian 32-bit integers: signature, version (unused),
            # header size, number of entries, size of one entry.
            signature, _, header_size, count, entry_size = (
                int.from_bytes(header[i:i + 4], "little") for i in range(0, 20, 4)
            )
            if signature != 0x4D41484D:  # "MAHM"
                return {}
            for index in range(count):
                entry = ctypes.string_at(view + header_size + index * entry_size, 1304)
                name = entry[:260].split(b"\0")[0].decode(errors="replace")
                value = ctypes.c_float.from_buffer_copy(entry[1300:1304]).value
                if value < 3e38:  # FLT_MAX means "no data"
                    values[name] = value
        finally:
            kernel32.UnmapViewOfFile(view)
    finally:
        kernel32.CloseHandle(mapping)
    return values


def read_rtss_fps() -> float | None:
    """Return the FPS measured by RivaTuner Statistics Server, or None.

    RTSS tracks every 3D application. The one in the foreground is preferred;
    otherwise, the one that rendered a frame most recently.

    Like Afterburner, RTSS shares its data through a named memory block
    ("RTSSSharedMemoryV2"): a header, then one 284-byte entry per application
    with its process id, the start and end times of the last measurement
    window, and the number of frames drawn in it.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenFileMappingW.restype = wintypes.HANDLE
    kernel32.MapViewOfFile.restype = ctypes.c_void_p
    kernel32.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD,
                                       wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
    kernel32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    kernel32.GetTickCount.restype = wintypes.DWORD
    file_map_read = 4
    mapping = kernel32.OpenFileMappingW(file_map_read, False, "RTSSSharedMemoryV2")
    if not mapping:
        return None  # RTSS is not running
    try:
        view = kernel32.MapViewOfFile(mapping, file_map_read, 0, 0, 0)
        if not view:
            return None
        try:
            header = ctypes.string_at(view, 20)
            # Five little-endian 32-bit integers: signature, version, size of one
            # entry, offset of the entries from the start of the block, count.
            signature, version, entry_size, array_offset, count = (
                int.from_bytes(header[i:i + 4], "little") for i in range(0, 20, 4)
            )
            # Version 2.0 is the first with the per-application frame counters.
            if signature != 0x52545353 or version < 0x00020000:  # "RTSS"
                return None
            user32 = ctypes.WinDLL("user32")
            foreground = wintypes.DWORD()
            user32.GetWindowThreadProcessId(user32.GetForegroundWindow(),
                                            ctypes.byref(foreground))
            now = kernel32.GetTickCount()
            best: tuple[bool, int, float] | None = None
            for index in range(count):
                entry = ctypes.string_at(view + array_offset + index * entry_size, 284)
                pid = int.from_bytes(entry[0:4], "little")
                # Start time, end time (milliseconds) and frame count of the
                # last measurement window of this application.
                time0, time1, frames = (
                    int.from_bytes(entry[i:i + 4], "little") for i in (268, 272, 276)
                )
                # Skip empty slots and applications that stopped rendering. The
                # subtraction is masked to 32 bits because GetTickCount wraps
                # around after about 49 days.
                if not pid or time1 <= time0 or (now - time1) & 0xFFFFFFFF > 2000:
                    continue
                # Sort key: foreground first, then the most recent frame.
                key = (pid == foreground.value, time1, 1000 * frames / (time1 - time0))
                if best is None or key[:2] > best[:2]:
                    best = key
            return best[2] if best else None
        finally:
            kernel32.UnmapViewOfFile(view)
    finally:
        kernel32.CloseHandle(mapping)


# --- Diagnostics ----------------------------------------------------------------


def main() -> None:
    """Print every reading the machine offers, to find out why a figure is missing.

        python -m usb_dashboard.sensors

    A widget that shows a dash has no reading of the name it looks for. This lists
    the names Afterburner publishes, what RivaTuner sees and what the NVIDIA driver
    says, so that a missing figure can be traced to its cause: a program that is not
    running, a sensor that is not enabled, or a different spelling.
    """
    readings = read_afterburner()
    print("MSI Afterburner (shared memory):")
    if readings:
        for name, value in sorted(readings.items()):
            print(f"  {name}: {value:g}")
    else:
        print("  not running, or no reading enabled (start Afterburner, as administrator)")
    fps = read_rtss_fps()
    print(f"RivaTuner (frame rate): {'not running or no 3D program' if fps is None else f'{fps:.0f} fps'}")
    try:
        gpu = NvidiaGpu()
    except OSError:
        print("NVIDIA driver (NVML): not available")
        return
    usage, clock, temperature = gpu.read()
    print(f"NVIDIA driver (NVML): {gpu.name}: usage {usage} %, clock {clock} MHz, "
          f"temperature {temperature} C, fans {gpu.fan_rpm()} RPM")


if __name__ == "__main__":
    main()


# --- Static information ---------------------------------------------------
#
# The readers above are sampled at every refresh. The one below is asked once.


def ram_speed() -> int | None:
    """Return the RAM's configured speed in MT/s (it does not change).

    Asked once, at start-up: it needs a PowerShell process (WMI has no
    lighter interface from ctypes), which is too slow to repeat every refresh.
    """
    try:
        output = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-CimInstance Win32_PhysicalMemory | "
             "Select-Object -First 1).ConfiguredClockSpeed"],
            capture_output=True, text=True, timeout=15,
            # No console window flashing on the screen when started at login.
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return int(output.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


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


# --- Wiring ---------------------------------------------------------------------


def default_readers() -> metrics.Readers:
    """The readers of the metrics service, wired to the Windows sources.

    This is the only place that connects the hardware to the collector, which is
    why it is left out of the coverage (see .coveragerc): each function below is a
    one-line call to a library, and the logic that uses their results is tested in
    metrics.py. The NVIDIA card is opened once here, as the service starts.
    """
    perf = PerfCounters(r"\Processor Information(_Total)\% Processor Utility",
                        r"\Processor Information(_Total)\% Processor Performance")
    try:
        nvidia = NvidiaGpu()
    except OSError:
        nvidia = None  # no NVIDIA driver: the GPU figures come from Afterburner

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

    def drive_usage(drive: str) -> float:
        """Percent used of a drive ("C:"); OSError when it is not available."""
        return psutil.disk_usage(drive + "\\").percent

    def static() -> dict:
        """The facts that do not change: names, base frequency, RAM speed (slow)."""
        frequency = psutil.cpu_freq()
        return {"cpu_name": cpu_name(), "cpu_threads": psutil.cpu_count(),
                "cpu_base_mhz": frequency.max if frequency else None,
                "gpu_name": nvidia.name if nvidia else None, "ram_speed": ram_speed()}

    def audio() -> list[tuple[str, str, float | None, bool]]:
        """The default output and input devices, as widgets/audio.audio_devices() gives them."""
        # Imported here, not at the top: the widgets package reads the configuration when
        # it is imported (through its palette), and pycaw is only loaded when first needed.
        from usb_dashboard.widgets.audio import audio_devices
        return audio_devices()

    def address() -> str | None:
        """This computer's IPv4 address on the local network, from the interfaces that are up."""
        stats = psutil.net_if_stats()
        found = []
        for name, addresses in psutil.net_if_addrs().items():
            if name in stats and not stats[name].isup:
                continue
            found += [item.address for item in addresses if item.family == socket.AF_INET]
        return metrics.pick_address(found)

    return metrics.Readers(
        perf=perf.read, afterburner=read_afterburner, rtss_fps=read_rtss_fps,
        nvidia=nvidia_figures, memory=memory, network=network, disk=disk,
        processes=metrics.read_processes, drive_usage=drive_usage, static=static,
        address=address, audio=audio)
