"""Top processes: the programs that use the most processor time or memory.

Processes are grouped by name: a web browser runs dozens of processes, and what
the user wants to know is "the browser uses 30 %", not one line per tab.
"""

from __future__ import annotations

from collections.abc import Iterable

import psutil

from usb_dashboard.drawing import bar, card, fit, format_size, get_font
from usb_dashboard.palette import CYAN, MUTED, TEXT

from .base import Widget

# Windows' bookkeeping entries, which are not programs: "System Idle Process" counts
# the time the processor does nothing, which would always top the list.
IGNORED = {"System Idle Process", "Idle"}


def top_processes(snapshots: Iterable[tuple[str, float, float]], sort_by: str,
                  count: int) -> list[tuple[str, float]]:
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


class Processes(Widget):
    """One line per program: its name, its share as a bar, and the figure."""

    type = "processes"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.sort_by = str(options["sort_by"])
        self.count = int(options["count"])
        # Empty until the first update: draw() shows a hint rather than a blank card.
        self.rows: list[tuple[str, float]] = []
        # A CPU share is measured between two calls, so the first call always reports
        # zero for everybody. Make that call now, at start-up: the first refresh then
        # measures a real interval instead of showing five seconds of zeros.
        try:
            read_processes()
        except psutil.Error:
            pass  # the first update will try again

    def update(self) -> None:
        """List the processes and keep the largest."""
        self.rows = top_processes(read_processes(), self.sort_by, self.count)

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
