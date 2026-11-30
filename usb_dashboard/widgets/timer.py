"""Timer: a countdown (a Pomodoro, a pasta timer...) or a stopwatch.

It is driven by keyboard shortcuts (see config.HOTKEY_ACTIONS): one starts and
pauses it, one resets it. They are global shortcuts, so the timer can be started
from a game or an editor, and they act on every timer of the dashboard at once:
there is rarely more than one, and per-timer shortcuts would multiply the keys to
remember.

The time is measured with a monotonic clock, not the wall clock: changing the
computer's time (or a daylight saving switch) must not make a countdown jump.
"""

from __future__ import annotations

import math
import threading
import time
import weakref
from collections.abc import Callable

from usb_dashboard.drawing import card, get_font
from usb_dashboard.palette import ACCENT, ERROR, MUTED, SUCCESS, TEXT

from .base import Widget

try:  # Windows only; elsewhere the timer simply does not beep.
    import winsound
except ImportError:  # pragma: no cover - the project runs on Windows
    winsound = None


class Stopwatch:
    """Elapsed time that can be started, paused, resumed and reset.

    Thread-safe: the shortcuts act from their own thread while the screen thread
    reads the time.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._started_at: float | None = None  # None while paused or stopped
        self._before = 0.0  # time accumulated before the current run

    @property
    def running(self) -> bool:
        """Whether the time is currently flowing."""
        with self._lock:
            return self._started_at is not None

    def elapsed(self) -> float:
        """Seconds counted so far."""
        with self._lock:
            running = self._clock() - self._started_at if self._started_at is not None else 0.0
            return self._before + running

    def toggle(self) -> None:
        """Start if stopped, pause if running."""
        # Pausing folds the current run into `_before`: after that, elapsed() is
        # `_before` alone, and a later start begins a new run on top of it.
        with self._lock:
            if self._started_at is None:
                self._started_at = self._clock()
            else:
                self._before += self._clock() - self._started_at
                self._started_at = None

    def reset(self) -> None:
        """Back to zero, stopped."""
        with self._lock:
            self._started_at, self._before = None, 0.0


def format_clock(seconds: float) -> str:
    """Format a duration as MM:SS, or H:MM:SS from one hour on."""
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


# Every timer alive, so that a shortcut can reach them all. A weak set: a timer that
# is no longer used (after a configuration change in the tests, for instance)
# disappears from it on its own.
_timers: "weakref.WeakSet[Timer]" = weakref.WeakSet()


def toggle_all() -> None:
    """Start or pause every timer (the start/pause shortcut)."""
    for timer in list(_timers):
        timer.toggle()


def reset_all() -> None:
    """Reset every timer (the reset shortcut)."""
    for timer in list(_timers):
        timer.reset()


class Timer(Widget):
    """A label, the time in large digits, and the state under it."""

    type = "timer"

    def __init__(self, options, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(options)
        self.label = str(options["label"]).strip() or "Timer"
        self.countdown = options["mode"] == "countdown"
        self.total = int(options["minutes"]) * 60
        self.beep = bool(options["beep"])
        self.watch = Stopwatch(clock)
        self._beeped = False  # the end of a countdown beeps once, not at every refresh
        _timers.add(self)

    # --- State -------------------------------------------------------------------

    def remaining(self) -> float:
        """Seconds left of a countdown (never below zero)."""
        return max(0.0, self.total - self.watch.elapsed())

    def finished(self) -> bool:
        """Whether a countdown has reached zero."""
        return self.countdown and self.remaining() <= 0

    def toggle(self) -> None:
        """Start or pause; on a finished countdown, start a new one."""
        # After DONE the start key means "again": the user would otherwise have to press
        # reset first, which is two keys for the most common thing to do.
        if self.finished():
            self.reset()
        self.watch.toggle()

    def reset(self) -> None:
        """Back to the start, stopped."""
        self.watch.reset()
        self._beeped = False

    def refresh_seconds(self) -> float | None:
        """One refresh a second while the time is flowing, so the seconds tick."""
        return 1.0 if self.watch.running and not self.finished() else None

    def update(self) -> None:
        """Beep once when a countdown ends (if wanted), and stop the clock there."""
        # `_beeped` makes the end a one-time event even though update() runs at every
        # refresh: without it the timer would beep every few seconds for ever.
        if self.finished() and not self._beeped:
            self._beeped = True
            if self.watch.running:
                self.watch.toggle()  # freeze at zero instead of counting on
            if self.beep and winsound is not None:
                try:
                    winsound.Beep(880, 400)
                except RuntimeError:
                    pass  # no sound device: the red "DONE" is enough

    # --- Drawing -----------------------------------------------------------------

    def display_time(self) -> str:
        """The time to show: what is left of a countdown, or the stopwatch's time."""
        if self.countdown:
            # Round up, so that "00:00" only appears when the time is really over
            # (with rounding down, the last second would already show zero).
            return format_clock(math.ceil(self.remaining()))
        return format_clock(self.watch.elapsed())

    def status(self) -> tuple[str, str]:
        """The state's word and its colour."""
        if self.finished():
            return "DONE", ERROR
        if self.watch.running:
            return "RUNNING", SUCCESS
        if self.watch.elapsed() > 0:
            return "PAUSED", ACCENT
        return "READY", MUTED

    def draw(self, draw) -> None:
        """Draw the card, the time in the middle and the state below it."""
        width, height = self.size
        mode = "COUNTDOWN" if self.countdown else "STOPWATCH"
        card(draw, (0, 0, width - 1, height - 1), self.label.upper(), mode)
        word, color = self.status()
        # The digits turn red at the end, so the state is visible from afar.
        digits_color = ERROR if word == "DONE" else TEXT
        draw.text((width // 2, 52), self.display_time(), font=get_font(40), fill=digits_color,
                  anchor="mm")
        draw.text((width // 2, height - 14), word, font=get_font(13), fill=color, anchor="mm")
