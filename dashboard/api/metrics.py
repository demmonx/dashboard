"""The machine's figures, measured once for everybody: the collector.

The dashboard does not read the hardware itself. This module (run by the metrics
service, see metrics_api.py) samples every source on one background thread, turns
the raw readings into figures (usage capped at 100, frequency from a percentage,
rates from byte counters...) and keeps the latest snapshot for the REST API.

Why one sampler and not one reader per widget: most figures are differences
between two readings (CPU usage, network and disk rates, per-process CPU). Read by
several widgets a few milliseconds apart, they would be meaningless. Sampling here,
at one steady rhythm, gives every widget the same consistent numbers.

Nothing in this module touches the hardware directly: the sources are passed in as
a Readers object (the real ones are built in sensors.py), so the logic can be
tested with fake readings.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import psutil

from datetime import datetime

from dashboard.api import history
from dashboard.sensors import diagnosis
from dashboard.sensors.readings import cpu_temperature, find_reading

# How many programs are kept per ranking. The USB widgets show between one and five,
# the web dashboard can ask for up to ten, so the collector keeps the larger number
# and each client takes the first ones it needs.
TOP_PROCESSES = 10
# Windows' bookkeeping entries, which are not programs: "System Idle Process" counts
# the time the processor does nothing, which would always top the list.
IGNORED = {"System Idle Process", "Idle"}
# Rates need two readings. The collector takes the first one at start-up and the
# second after this short delay, so that the first snapshot already has rates.
FIRST_GAP_SECONDS = 1.0
# The list of programs is read on its own thread, at this slower rhythm. Listing every
# process is by far the most expensive reading (seconds on Windows when psutil has to
# fall back to its slow path), and while it ran inside the main round it held up the
# other figures and starved the HTTP threads of the GIL: the clients timed out. A
# ranking of programs does not need to move every two seconds anyway.
PROCESS_SECONDS = 4.0
# The rankings before the first list of programs has been read.
NO_RANKINGS = {"cpu": [], "memory": []}
# The two audio entries of the snapshot, always in this order: the default output
# first, then the default input. A missing device is shown with this name.
AUDIO_KINDS = ("OUTPUT", "INPUT")
NO_DEVICE = "No device"


@dataclass
class Readers:
    """The hardware sources the collector reads. Each one may return None or raise.

    A failing source means "no data this time" for the figures that need it, and
    the other figures are not affected. Each field is documented with what it
    returns; the real readers are built by sensors.default_readers().
    """

    # (CPU utility %, CPU performance % of the base frequency), either may be None.
    perf: Callable[[], tuple[float | None, float | None]]
    # Monitoring program readings by name, e.g. {"CPU temperature": 61.0}.
    afterburner: Callable[[], dict[str, float]]
    # Frames per second measured by RivaTuner, or None.
    rtss_fps: Callable[[], float | None]
    # (usage %, clock MHz, temperature °C, fan RPM) of the NVIDIA card, None without one.
    nvidia: Callable[[], tuple[float | None, float | None, float | None, float | None] | None]
    # (bytes used, bytes total, percent used) of the memory.
    memory: Callable[[], tuple[float, float, float]]
    # (bytes received, bytes sent) since boot, all interfaces together.
    network: Callable[[], tuple[float, float]]
    # (bytes read, bytes written) since boot, all disks together; None without statistics.
    disk: Callable[[], tuple[float, float] | None]
    # The programs as (name, CPU share %, memory bytes), one entry per process.
    processes: Callable[[], list[tuple[str, float, float]]]
    # Percent used of one drive, given as "C:"; raises OSError when it is not available.
    drive_usage: Callable[[str], float]
    # Facts that do not change while the machine runs (names, base frequency, RAM
    # speed). Slow to read, so the collector asks for them once, in the background.
    static: Callable[[], dict]
    # This computer's address on the local network, or None (see pick_address).
    address: Callable[[], str | None] = lambda: None
    # The default output and input devices as (kind, name, volume %, muted), as
    # widgets/audio.audio_devices() gives them, or None. Optional: without it the
    # snapshot says "No device" for both.
    audio: Callable[[], list[tuple[str, str, float | None, bool]] | None] = lambda: None


def pick_address(addresses: list[str]) -> str | None:
    """The address of this computer on the local network, among its IPv4 addresses.

    Loopback (127.x) and link-local (169.254.x) addresses are never shown. Among the others,
    the home network (192.168.x) comes first, then 10.x, then 172.16 to 172.31: the
    virtual adapters of a computer usually use the last ones.
    """
    usable = [address for address in addresses
              if address and not address.startswith(("127.", "169.254.", "0."))]

    def rank(address: str) -> int:
        """Lower is better: the home network first."""
        if address.startswith("192.168."):
            return 0
        if address.startswith("10."):
            return 1
        if re.match(r"172\.(1[6-9]|2[0-9]|3[01])\.", address):
            return 2
        return 3
    return min(usable, key=rank) if usable else None


# How many rounds in a row a source must give nothing before it is reported.
PROBLEM_ROUNDS = 3


def _print_line(message: str) -> None:
    """Print a diagnosis line with the time, flushed at once (the log may be a file)."""
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", flush=True)


def _problems_of(utility, performance, afterburner, readers, memory, network, disk,
                 processes, audio) -> dict[str, str]:
    """The messages of the sources that gave nothing in this round (see diagnosis)."""
    return diagnosis.problems({
        "perf": utility is not None or performance is not None,
        "afterburner": bool(afterburner),
        "rtss": _safely(readers.rtss_fps, None) is not None,
        "nvidia": _safely(readers.nvidia, None) is not None,
        "memory": memory is not None,
        "network": network is not None,
        "disk": disk is not None,
        # `processes` is already a yes or no: whether the last list had any program.
        "processes": bool(processes),
        # `audio` is already the figures (dictionaries), not the raw readings.
        "audio": any(item["name"] != "No device" for item in audio),
    })


def _safely(source: Callable, default):
    """Call a reader; its default if it raises.

    Deliberately broad: a driver or a COM library can raise many unrelated errors,
    and one broken source must never stop the collector.
    """
    try:
        return source()
    except Exception as error:  # noqa: BLE001  (any failure of any source)
        # The reason is written once for each source and each distinct error, so that a
        # reader that always fails is visible in the log without flooding it.
        name = getattr(source, "__qualname__", repr(source))
        reason = f"{type(error).__name__}: {error}"
        if _failures.get(name) != reason:
            _failures[name] = reason
            print(f"reader {name} failed: {reason}", flush=True)
        return default


# The last failure written for each reader, see _safely.
_failures: dict[str, str] = {}


def cpu_figures(utility: float | None, performance: float | None,
                base_mhz: float | None, afterburner: dict[str, float]) -> dict:
    """The processor's usage, frequency and temperature, from the raw readings.

    The usage is capped at 100 because a boosting CPU can report more. The frequency
    is the base one scaled by the performance percentage; without a base frequency
    the percentage means nothing, so the frequency is None.
    """
    usage = min(utility, 100.0) if utility is not None else None
    mhz = base_mhz * performance / 100 if performance is not None and base_mhz else None
    return {"usage": usage, "mhz": mhz, "temperature": cpu_temperature(afterburner)}


def gpu_figures(nvidia: tuple | None, afterburner: dict[str, float],
                rtss_fps: float | None) -> dict:
    """The graphics card's figures: the NVIDIA driver's, or Afterburner's for other brands.

    The frame rate comes from RivaTuner when a game is measured, else from
    Afterburner ("or" also skips a reading of 0).
    """
    fps = rtss_fps or afterburner.get("Framerate")
    if nvidia is not None:
        usage, mhz, temperature, fan = nvidia
    else:
        # Afterburner's tachometer is in RPM; its "fan speed" is a percentage.
        usage = afterburner.get("GPU usage")
        mhz = afterburner.get("Core clock")
        temperature = afterburner.get("GPU temperature")
        fan = find_reading(afterburner, ["fan", "tach"], exclude=["cpu"])
    return {"usage": usage, "mhz": mhz, "temperature": temperature, "fan": fan, "fps": fps}


def audio_figures(devices) -> list[dict]:
    """The default output and input as two entries, output first, from the audio readings.

    Always exactly two entries, so that the web dashboard never has to handle a
    missing list: a direction with no reading (no device, or the reader failed)
    becomes "No device" with an unknown volume. The volume is kept as it is read.
    """
    found = {kind: (name, volume, muted) for kind, name, volume, muted in devices or []}
    figures = []
    for kind in AUDIO_KINDS:
        name, volume, muted = found.get(kind, (NO_DEVICE, None, False))
        figures.append({"kind": kind, "name": name, "volume": volume, "muted": bool(muted)})
    return figures


def read_processes() -> list[tuple[str, float, float]]:
    """(name, cpu %, memory bytes) of every process, CPU as a share of the whole machine.

    psutil gives each process's CPU use since the previous call, per core (a busy
    process on 16 cores can show 1600 %): it is divided by the number of cores so
    that the figures add up to 100 % like in Task Manager. The very first call
    reports 0 for everyone, since there is no previous call to compare with.
    """
    cores = psutil.cpu_count() or 1
    snapshots = []
    # process_iter keeps the Process objects between calls, which is what makes
    # cpu_percent() measure since the last refresh.
    for process in psutil.process_iter(["name", "cpu_percent", "memory_info"]):
        # `info` holds the fields that process_iter was asked for, read in one go: it
        # is much cheaper than asking each process separately, and it cannot raise
        # for a process that exits in between (the fields are None instead).
        info = process.info
        # Some fields are unreadable for protected system processes: psutil puts
        # None there instead of raising, so treat them as zero.
        name = info.get("name") or "?"
        cpu = (info.get("cpu_percent") or 0.0) / cores
        memory = info["memory_info"].rss if info.get("memory_info") else 0
        snapshots.append((name.removesuffix(".exe"), cpu, memory))
    return snapshots


def top_processes(snapshots, sort_by: str, count: int) -> list[tuple[str, float]]:
    """The `count` largest programs, from (name, cpu %, memory bytes) snapshots.

    Values of processes with the same name are added up; the result is a list of
    (name, value), largest first, where value is a CPU percentage or a byte count.
    """
    # Add up the figures of processes that share a name. The sum of CPU shares is
    # meaningful (the browser as a whole uses this much); so is the sum of memory,
    # although shared pages are counted once per process (an overestimate, which is
    # the same one Task Manager's "Details" tab makes).
    totals: dict[str, float] = {}
    for name, cpu, memory in snapshots:
        if name in IGNORED:
            continue
        totals[name] = totals.get(name, 0.0) + (cpu if sort_by == "cpu" else memory)
    # Sort by value, then by name so that equal values keep a stable order between
    # refreshes instead of swapping places.
    ranked = sorted(totals.items(), key=lambda item: (-item[1], item[0].lower()))
    return ranked[:count]


class Collector(threading.Thread):
    """Samples every source every few seconds, records the history, keeps the latest figures.

    A daemon thread, so that it never keeps the program alive. `sample_once()` does
    one round and can be called directly (the tests do, with a fake clock).
    """

    def __init__(self, readers: Readers, store: history.History | None = None,
                 interval: float = history.SAMPLE_SECONDS,
                 clock: Callable[[], float] = time.monotonic,
                 report: Callable[[str], None] | None = None,
                 process_interval: float = PROCESS_SECONDS) -> None:
        super().__init__(name="metrics", daemon=True)
        self.readers = readers
        self.process_interval = process_interval
        # The last rankings of programs, and whether that list had anything in it (for
        # the diagnosis). Written by the process thread, read by every round.
        self._rankings: dict = NO_RANKINGS
        self._processes_seen = False
        # Where the diagnosis lines go: the console, or the daemon's log when it is redirected.
        self.report = report or _print_line
        # How many rounds in a row each source has gone without a reading, and the ones already
        # reported as missing: a source is reported once it has been missing for a few rounds,
        # so that a reader that is slow to start does not raise a false alarm.
        self._missing: dict[str, int] = {}
        self._reported: set[str] = set()
        self.history = store if store is not None else history.History(clock)
        self.interval = interval
        self._lock = threading.Lock()
        self._latest: dict | None = None
        self._static: dict = {}
        self._halt = threading.Event()
        self._last_error: str | None = None  # the last reported failure, to report it once
        # The totals of the cumulative counters for the current round, read by the
        # rate meters below (a meter reads its value through this dictionary).
        self._totals: dict[str, float] = {}
        self._meters = {name: history.RateMeter(lambda name=name: self._totals[name], clock)
                        for name in ("net_down", "net_up", "disk_read", "disk_write")}

    def _report_problems(self, current: dict[str, str]) -> None:
        """Count the rounds without a reading, and write a line once a source has been missing
        for PROBLEM_ROUNDS rounds in a row, and another when it is back."""
        for name in list(self._missing):
            if name not in current:
                del self._missing[name]
        for name in current:
            self._missing[name] = self._missing.get(name, 0) + 1
        for name, message in current.items():
            if self._missing[name] == PROBLEM_ROUNDS:
                self._reported.add(name)
                self.report(f"no data: {message}")
        for name in sorted(self._reported - set(current)):
            self._reported.discard(name)
            self.report(f"data is back: {name}")

    def _rate(self, name: str, total: float | None) -> float | None:
        """The rate of a cumulative counter, or None when its reading is missing.

        A missing reading is skipped rather than fed to the meter: the meter keeps
        its last reference, so the next rate spans both intervals instead of
        being wrong.
        """
        if total is None:
            return None
        self._totals[name] = total
        return self._meters[name]()

    def sample_once(self) -> dict:
        """Read every source once, store the snapshot and record the history; return it."""
        readers = self.readers
        utility, performance = _safely(readers.perf, (None, None))
        afterburner = _safely(readers.afterburner, {})
        cpu = cpu_figures(utility, performance, self._static.get("cpu_base_mhz"), afterburner)
        # The thread count is a fact, read once with the other static information.
        cpu["threads"] = self._static.get("cpu_threads")
        gpu = gpu_figures(_safely(readers.nvidia, None), afterburner,
                          _safely(readers.rtss_fps, None))
        memory = _safely(readers.memory, None) or (None, None, None)
        ram = dict(zip(("used", "total", "percent"), memory))
        network = _safely(readers.network, None)
        down, up = ((self._rate("net_down", network[0]), self._rate("net_up", network[1]))
                    if network else (None, None))
        disk = _safely(readers.disk, None)
        read, write = ((self._rate("disk_read", disk[0]), self._rate("disk_write", disk[1]))
                       if disk else (None, None))
        # The programs are not read here but on their own thread (see PROCESS_SECONDS):
        # the round takes the last rankings it produced.
        with self._lock:
            rankings, processes_seen = self._rankings, self._processes_seen
        audio = audio_figures(_safely(readers.audio, None))
        self._report_problems(_problems_of(utility, performance, afterburner, readers, memory,
                                           network, disk, processes_seen, audio))
        snapshot = {
            "cpu": cpu,
            "gpu": gpu,
            "ram": ram,
            "network": {"down": down, "up": up, "address": _safely(readers.address, None)},
            "disk_io": {"read": read, "write": write},
            "processes": rankings,
            "audio": audio,
        }
        # The graphs' figures: the same numbers the cards show.
        for metric, value in (("cpu", cpu["usage"]), ("gpu", gpu["usage"]),
                              ("ram", ram["percent"]), ("net_down", down), ("net_up", up)):
            if value is not None:
                self.history.record(metric, float(value))
        with self._lock:
            self._latest = snapshot
        return snapshot

    def sample_processes(self) -> dict:
        """Read the list of programs once and keep its two rankings; return them.

        Runs on the process thread (see run()); the next rounds of sample_once() put
        these rankings in their snapshots.
        """
        processes = _safely(self.readers.processes, [])
        rankings = {sort: top_processes(processes, sort, TOP_PROCESSES)
                    for sort in ("cpu", "memory")}
        with self._lock:
            self._rankings, self._processes_seen = rankings, bool(processes)
        return rankings

    def latest(self) -> dict | None:
        """The most recent snapshot, or None before the first sample."""
        with self._lock:
            return self._latest

    def static(self) -> dict:
        """The facts that do not change (empty until they have been read)."""
        with self._lock:
            return dict(self._static)

    def _load_static(self) -> None:
        """Read the static facts; runs in its own thread because it can be slow."""
        facts = _safely(self.readers.static, {})
        with self._lock:
            self._static = facts

    def run(self) -> None:
        """Sample until stopped: twice at start-up (the rates need it), then at each interval.

        The programs are listed by a second thread at their own rhythm, so that a slow
        listing never delays the other figures.
        """
        threading.Thread(target=self._process_loop, name="metrics-processes", daemon=True).start()
        self._round()
        threading.Thread(target=self._load_static, name="metrics-static", daemon=True).start()
        self._halt.wait(FIRST_GAP_SECONDS)
        while not self._halt.is_set():
            self._round()
            self._halt.wait(self.interval)

    def _process_loop(self) -> None:
        """List the programs until stopped, every process_interval seconds."""
        while not self._halt.is_set():
            self._round(self.sample_processes)
            self._halt.wait(self.process_interval)

    def _round(self, step: Callable[[], object] | None = None) -> None:
        """One sample (sample_once by default). A bug in it must not stop the figures for
        ever: it is reported, once per message."""
        try:
            (step or self.sample_once)()
        except Exception as error:  # noqa: BLE001  (any bug, the thread must go on)
            message = f"{type(error).__name__}: {error}"
            if message != self._last_error:
                self._last_error = message
                print(f"metrics: a sample failed, sampling goes on: {message}", flush=True)

    def stop(self) -> None:
        """Ask the thread to end after its current sample."""
        self._halt.set()
