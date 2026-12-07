"""Every process of Windows in one reading: the decoding of the system's process table.

Why not psutil: psutil reads each process on its own. For the processes it may not
open with full rights (services, System, the antivirus: a third of them on a usual
machine), it falls back on asking Windows for the table of *every* process, and it
does so again for each of those processes and for each field. With a few hundred
processes the list took five seconds or more, during which the metrics service
answered nobody (see metrics.PROCESS_SECONDS).

The same table, asked for once (NtQuerySystemInformation with
SystemProcessInformation), holds the name, the CPU time and the working set of every
process, without opening any of them. windows.py makes that one call; this module
decodes the bytes it returns and turns the CPU times into shares of the machine. It
touches no hardware and no Windows function, so it is tested with hand-made tables.
"""

from __future__ import annotations

import struct
import time
from collections.abc import Callable

# The layout of SYSTEM_PROCESS_INFORMATION on 64-bit Windows (winternl.h and the
# documented layout of the Native API). The entries follow each other in one buffer;
# each starts with the offset of the next one, 0 for the last. Only the fields used
# are listed. These offsets mirror a C structure: do not change them without checking.
NEXT_ENTRY = 0          # ULONG NextEntryOffset
CREATE_TIME = 32        # LARGE_INTEGER CreateTime (tells a reused process id apart)
USER_TIME = 40          # LARGE_INTEGER UserTime, in 100 ns units
KERNEL_TIME = 48        # LARGE_INTEGER KernelTime, in 100 ns units
NAME_LENGTH = 56        # UNICODE_STRING ImageName: USHORT Length, in bytes
NAME_POINTER = 64       # UNICODE_STRING ImageName: PWSTR Buffer (an address in the buffer)
PROCESS_ID = 80         # HANDLE UniqueProcessId
WORKING_SET = 144       # SIZE_T WorkingSetSize, in bytes (what psutil calls rss)
ENTRY_SIZE = 152        # the end of the last field read: an entry is at least this long

# CPU times are counted in units of 100 nanoseconds.
TICKS_PER_SECOND = 10_000_000

# Two processes have no image name in the table; these are the names Task Manager
# and psutil give them. The first one is ignored by the rankings (metrics.IGNORED).
UNNAMED = {0: "System Idle Process", 4: "System"}


def parse(buffer, base: int) -> list[tuple[int, int, str, int, int]]:
    """The processes of a table, as (pid, create time, name, CPU ticks, working set bytes).

    `buffer` holds the table as Windows wrote it (bytes, or a ctypes buffer) and
    `base` is the address where it lies in memory: each name is given as an address,
    turned here into a position in the buffer. A name that points outside the buffer
    is treated as missing rather than read from elsewhere.
    """
    processes = []
    offset = 0
    size = len(buffer)
    while offset + ENTRY_SIZE <= size:
        (following,) = struct.unpack_from("<I", buffer, offset + NEXT_ENTRY)
        create, user, kernel = struct.unpack_from("<qqq", buffer, offset + CREATE_TIME)
        (length,) = struct.unpack_from("<H", buffer, offset + NAME_LENGTH)
        (pointer,) = struct.unpack_from("<Q", buffer, offset + NAME_POINTER)
        (pid,) = struct.unpack_from("<Q", buffer, offset + PROCESS_ID)
        (working_set,) = struct.unpack_from("<Q", buffer, offset + WORKING_SET)
        start = pointer - base
        if pointer and 0 <= start and start + length <= size:
            name = bytes(buffer[start:start + length]).decode("utf-16-le", errors="replace")
        else:
            name = UNNAMED.get(pid, "?")
        processes.append((pid, create, name, user + kernel, working_set))
        if following == 0:
            break
        offset += following
    return processes


class CpuShares:
    """Turns the processes' total CPU times into shares of the machine since the last call.

    A process's share is the CPU time it used since the previous call, divided by the
    time that passed and by the number of cores, so that all shares add up to 100 %
    like in Task Manager. The first call, and a process seen for the first time, give
    0: there is nothing to compare with yet (psutil behaves the same).
    """

    def __init__(self, cores: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.cores = max(cores, 1)
        self.clock = clock
        # The CPU ticks of each process at the previous call, by (pid, create time): a
        # process id that Windows gives to a new process must not inherit the old times.
        self._previous: dict[tuple[int, int], int] = {}
        self._last_time: float | None = None

    def shares(self, processes) -> list[tuple[str, float, float]]:
        """(name without ".exe", CPU share %, working set bytes) from parse()'s processes."""
        now = self.clock()
        elapsed = None if self._last_time is None else now - self._last_time
        # The time that passed, in ticks of all the cores together.
        capacity = elapsed * TICKS_PER_SECOND * self.cores if elapsed else None
        current = {}
        result = []
        for pid, create, name, ticks, working_set in processes:
            key = (pid, create)
            current[key] = ticks
            before = self._previous.get(key)
            share = 0.0
            if capacity and before is not None:
                # A counter never goes back; max() guards against a bad reading.
                share = max(ticks - before, 0) * 100.0 / capacity
            result.append((name.removesuffix(".exe"), share, working_set))
        self._previous = current
        self._last_time = now
        return result
