"""Run the dashboard on the 3.5" USB screen, as a long-running process.

    python -m usb_dashboard.daemon   # --wait, --page 2, --preview out.png, --help

It builds the widgets of the configuration (see widgets/), refreshes them every
few seconds and sends only the changed parts to the screen through
usb_screen.py. With --wait, it waits for the screen and reconnects after an
unplug, so it can be started at login.

One refresh is: every widget of the current page reads its data (update) and
draws itself in a small image of its own (draw); the images are pasted onto one
full-screen image; the parts of that image that differ from the previous refresh
are sent to the screen. Sending is the slow step (the serial link takes about
2.5 s for a full screen), hence the effort to send as little as possible.

The daemon is meant to run for weeks, so it never gives up: if the screen is
unplugged, busy or stops answering, or if something unexpected goes wrong, it says
so in its log and tries again every few seconds (see supervise). Only Ctrl+C (or a
configuration error at start-up) ends it. --no-retry restores the old behaviour of
stopping at the first error, which is handy when debugging.

The dashboard can have several pages. Global keyboard shortcuts (see
hotkey_listener.py) change the page; the main loop then wakes up at once and
shows the new page without waiting for the next refresh. Only the page on screen
is updated: the widgets of the other pages are built at start-up but sleep.

Third-party packages: pip install pyserial pillow psutil pycaw
"""

from __future__ import annotations

import argparse
import sys
import time
import traceback
import weakref
from datetime import datetime
from pathlib import Path
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from usb_dashboard import config
from usb_dashboard import history
from usb_dashboard.connection_alert import ConnectionAlert
from usb_dashboard.pages import PageSwitcher
from usb_dashboard.usb_screen import (
    HEIGHT,
    WIDTH,
    Screen,
    ScreenError,
    SerialException,
    changed_boxes,
    find_port,
)

# Only needed for the type hints, and importing it here would load the widgets
# (and the palette) before the configuration is read: see main().
if TYPE_CHECKING:
    from usb_dashboard.widgets import Widget

# The wait between the start of two refreshes, in seconds. Sending a changed area
# takes a good part of it (the serial link needs about 2.5 s for a whole screen), so a
# much shorter period would not be kept while figures change. How often the sensors are
# read is separate: see Widget.update_seconds.
REFRESH_SECONDS = 3.0
WAIT_SECONDS = 5  # between two attempts to open the screen again
# A full picture takes about 2.5 s to send and a widget is drawn in milliseconds, so
# anything slower than this is a stall (a serial link or a driver not answering). It is
# logged with its duration, so that a stall can be matched with Windows events later.
SLOW_SECONDS = 4.0

# When each widget last read its data (monotonic seconds). Weak keys, so that the widgets
# of a configuration that is no longer used do not stay alive here.
_last_update: "weakref.WeakKeyDictionary[Widget, float]" = weakref.WeakKeyDictionary()

# Widgets whose failure has already been reported, so that a widget that fails at every
# refresh (every 5 seconds, for days) fills the log with one line, not thousands.
_reported_errors: set[tuple[str, str]] = set()


def log(message: str) -> None:
    """Print a timestamped line, flushed at once.

    Flushed because the daemon often runs with its output in a file (--log) and a
    message that sits in a buffer is lost if the process dies right after.
    """
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}", flush=True)


@dataclass
class Dashboard:
    """What the daemon shows: the pages, how to update them, and which is current."""

    pages: list[list[Widget]]  # the widgets of each page
    switcher: PageSwitcher  # the current page, changed by the keyboard shortcuts
    background: str  # the screen's background colour


def update_due(widget: Widget) -> bool:
    """Whether the widget must read its data now, and note the time if so."""
    # No clock to read for a widget that updates at every refresh: it is the common
    # case for the cheap ones, and it keeps their refresh free of any bookkeeping.
    if widget.update_seconds <= 0:
        return True
    now = time.monotonic()
    last = _last_update.get(widget)
    if last is not None and now - last < widget.update_seconds:
        return False  # read recently enough: draw with the figures it already has
    _last_update[widget] = now
    return True


def render(widgets: list[Widget], background: str) -> Image.Image:
    """Read fresh data (when due), draw each widget in its own image and place it on the screen."""
    image = Image.new("RGB", (WIDTH, HEIGHT), background)
    for widget in widgets:
        # One broken widget (a sensor that raises, a library that misbehaves) must
        # not take the whole dashboard down: its area stays empty and the others
        # keep working. The error is reported once, so that it can be fixed.
        try:
            if update_due(widget):
                widget.update()
            # Each widget draws with (0, 0) at its own corner and cannot paint
            # outside its rectangle, which is what lets the user move widgets
            # around freely.
            piece = Image.new("RGB", widget.size, background)
            widget.draw(ImageDraw.Draw(piece))
        except Exception as error:  # noqa: BLE001  (any failure of any widget)
            key = (widget.id, f"{type(error).__name__}: {error}")
            if key not in _reported_errors:
                _reported_errors.add(key)
                log(f"widget {widget.id!r} failed: {key[1]} (its area stays empty)")
            continue
        image.paste(piece, widget.position)
    return image


def hotkey_bindings(settings: config.Config,
                    switcher: PageSwitcher) -> list[tuple[str, Callable[[], None]]]:
    """The (shortcut, function) pairs to listen for, from the configuration.

    The functions only change the page or the timers' state: drawing stays in the
    main thread, which the switcher (or the timers' own refresh rate) wakes up.
    """
    # Imported here, not at the top: the widgets read the colours from the
    # configuration when they are imported, and this module is imported before the
    # configuration is loaded (see main).
    from usb_dashboard.widgets import timer

    # The configured actions and what each one does. The timer actions reach every
    # timer of the dashboard, whichever page it is on.
    # Every key of config.HOTKEY_ACTIONS must be here: an action that the editor offers
    # but that does nothing would be a trap (a test compares the two).
    actions = {"next_page": switcher.next, "previous_page": switcher.previous,
               "timer_toggle": timer.toggle_all, "timer_pause": timer.pause_all,
               "timer_resume": timer.resume_all, "timer_reset": timer.reset_all,
               "timer_more_minutes": timer.more_minutes_all,
               "timer_fewer_minutes": timer.fewer_minutes_all}
    bindings = [(settings.hotkeys[action], function) for action, function in actions.items()
                if settings.hotkeys.get(action)]
    for index, page in enumerate(settings.pages):
        if page.hotkey:
            # "index=index" captures this page's number: a plain closure would see
            # the last value of the loop for every page.
            bindings.append((page.hotkey, lambda index=index: switcher.go(index)))
    return bindings


def page_interval(widgets: list[Widget], default: float) -> float:
    """The time to wait before the next refresh of a page.

    Usually the default; shorter while a widget of the page needs it (a running
    timer wants a refresh each second). The shortest request wins.
    """
    # Ask every widget of the page: most answer None, and only a running timer asks
    # for something. The result can only be shorter than the default, never longer.
    requests = [widget.refresh_seconds() for widget in widgets]
    return min([default, *[seconds for seconds in requests if seconds is not None]])


def start_history(settings: config.Config) -> history.Sampler | None:
    """Start recording the figures the graphs need, if the configuration has a graph.

    Returns the running sampler, or None when no graph is configured (nothing to
    record, so no thread). The GPU is added when an NVIDIA driver is there.
    """
    # Every page counts: a graph on a hidden page still needs its past, and that is
    # exactly why recording is done by a thread rather than by the widget.
    if not any(widget.type == "graph" for page in settings.pages for widget in page.widgets):
        return None
    sources = history.default_sources()
    try:
        # Imported here: it loads a Windows library, and only graphs need it.
        from usb_dashboard.sensors import NvidiaGpu
        gpu = NvidiaGpu()
        sources["gpu"] = lambda: gpu.read()[0]
    except OSError:
        pass  # no NVIDIA card: a GPU graph will say it is collecting data, for ever
    sampler = history.Sampler(sources)
    sampler.start()
    return sampler


def refresh(screen: Screen, dashboard: Dashboard, previous: Image.Image,
            full: bool = False) -> tuple[Image.Image, int]:
    """Draw the current page and send what changed; return the image and the page shown.

    `previous` is the picture the screen shows. It is compared with the new one over
    the whole height, which is cheap (a few milliseconds) and needs no knowledge of
    the layout: after a page change, or a widget moved, whatever differs is found
    wherever it is. `full` sends everything regardless.
    """
    # Read the page once: a shortcut may change it while we draw, and the picture
    # and the comparison below must agree on which page this refresh is about.
    index = dashboard.switcher.index
    started = time.monotonic()
    image = render(dashboard.pages[index], dashboard.background)
    drawn = time.monotonic() - started
    if drawn > SLOW_SECONDS:
        log(f"slow drawing: {drawn:.1f} s for page {index + 1}")
    if full:
        boxes = [(0, 0, WIDTH, HEIGHT)]
    else:
        boxes = changed_boxes(previous, image)
    for box in boxes:
        started = time.monotonic()
        try:
            screen.show(image.crop(box), box[0], box[1])
        except Exception as error:
            # Logged here because supervise() only sees the error, not which part of
            # the picture was being sent when the link failed or stalled.
            elapsed = time.monotonic() - started
            log(f"send failed after {elapsed:.1f} s, box {box} of page {index + 1}: "
                f"{type(error).__name__}: {error}")
            raise
        elapsed = time.monotonic() - started
        if elapsed > SLOW_SECONDS:
            log(f"slow send: {elapsed:.1f} s for box {box} of page {index + 1}")
    return image, index


def run(dashboard: Dashboard, args, on_connected: Callable[[], None] | None = None) -> None:
    """Open the screen and update it until an error occurs.

    `args` carries the command-line options (port, brightness...). It only returns
    by raising: an unplugged screen gives a SerialException. `on_connected` is called
    once the screen answers, so that the caller can tell a screen that never worked
    from one that worked for hours and then went away.
    """
    port = args.port or find_port()
    screen = Screen(port)
    try:
        screen.set_brightness(args.brightness)
        # The first image goes out whole, since the screen shows whatever was
        # there before (the other program's picture, or nothing).
        shown = dashboard.switcher.index
        previous = render(dashboard.pages[shown], dashboard.background)
        screen.show(previous)
        # Only now do we know that the screen works: the port opened, and the first
        # picture went through.
        log(f"screen connected on {port}")
        if on_connected:
            on_connected()
        while True:
            started = time.monotonic()
            # --full: always send everything, as a workaround if partial updates
            # ever misbehave on a given screen.
            previous, shown = refresh(screen, dashboard, previous, args.full)
            # Sleep for what is left of the interval, so that the period stays
            # constant whether sending took 50 ms or 2 s. The sleep ends early if
            # a shortcut changes the page, so the key press is answered at once.
            interval = page_interval(dashboard.pages[shown], args.interval)
            dashboard.switcher.wait(max(0.0, interval - (time.monotonic() - started)))
    finally:
        # Free the serial port even on an error: Windows would otherwise keep it
        # busy until the process exits, and the --wait loop could not reopen it.
        screen.close()


def supervise(dashboard: Dashboard, args, alert: ConnectionAlert | None = None) -> None:
    """Run the dashboard for ever, reconnecting after any failure.

    Returns only if retrying is turned off (--no-retry) and an error occurs, by
    letting that error propagate. Ctrl+C always propagates. `alert`, if given, shows
    a notice on the Windows desktop for as long as the screen is unreachable.
    """
    # The last message printed, and whether the screen has worked since: a screen
    # that stays unplugged for an hour must not write 720 identical lines.
    # A dictionary rather than a plain variable: the inner function below must change
    # it, and Python would make an assignment to a variable of the enclosing function
    # create a new local one instead (without a `nonlocal` declaration).
    state = {"last": None}

    def connected() -> None:
        """The screen answered: the next failure is news again."""
        state["last"] = None
        if alert:
            alert.restored()

    while True:
        try:
            run(dashboard, args, on_connected=connected)
        except KeyboardInterrupt:
            raise
        # ScreenError is a SystemExit, so it needs its own clause. OSError covers what
        # Windows raises when a USB device vanishes (PermissionError, for instance)
        # and which pyserial does not always wrap in a SerialException.
        except (ScreenError, SerialException, OSError) as error:
            if args.no_retry:
                raise
            message = (str(error).splitlines() or [type(error).__name__])[0]
            # Shown at every failed attempt, not only the first: the alert ignores
            # repeats, and a daemon started while the screen is already missing
            # must warn too, not only one that lost a screen that had worked. The
            # notice does not carry the error's message: that goes to the log below.
            if alert:
                alert.lost()
            if message != state["last"]:
                state["last"] = message
                log(f"screen unavailable: {message} (retrying every {WAIT_SECONDS} s)")
        # Anything else is a bug. The dashboard still must not die for ever on a rare
        # one: the traceback is logged (every time, since it is rare and valuable)
        # and a new attempt starts, with a fresh connection.
        except Exception:  # noqa: BLE001
            if args.no_retry:
                raise
            log("unexpected error, restarting:\n" + traceback.format_exc().rstrip())
        time.sleep(WAIT_SECONDS)


def make_alert(args) -> ConnectionAlert | None:
    """The desktop notice for a lost screen, or None if turned off (--no-popup)."""
    if args.no_popup:
        return None
    # Imported here: it loads tkinter, which a run with --no-popup or --preview does
    # not need (and which may be missing on a minimal Python install).
    from usb_dashboard.popup import CornerPopup
    popup = CornerPopup()
    popup.start()
    return ConnectionAlert(popup)


def main() -> None:
    """Parse the command line, load the configuration and run until interrupted."""
    parser = argparse.ArgumentParser(description="PC dashboard on the 3.5-inch USB screen.")
    parser.add_argument("--port", help="serial port (detected if omitted), e.g. COM3")
    parser.add_argument("--brightness", type=int, default=60, help="0 to 100")
    parser.add_argument("--interval", type=float, default=REFRESH_SECONDS,
                        help="seconds between two refreshes (default 3)")
    parser.add_argument("--full", action="store_true",
                        help="send the whole screen every time (slower)")
    parser.add_argument("--wait", action="store_true",
                        help="kept for compatibility: waiting for the screen and "
                             "reconnecting is now the default")
    parser.add_argument("--no-retry", action="store_true",
                        help="stop at the first error instead of reconnecting (to debug)")
    parser.add_argument("--no-popup", action="store_true",
                        help="do not show a notice on the Windows desktop while "
                             "the screen is unreachable")
    parser.add_argument("--preview", metavar="PNG",
                        help="save an image instead of using the screen")
    parser.add_argument("--page", type=int, default=1,
                        help="page shown at start, or saved by --preview (default 1)")
    parser.add_argument("--log", metavar="FILE",
                        help="append messages and errors to this file (for start-up, with no console)")
    parser.add_argument("--config", metavar="XML",
                        help="configuration file (default: config.xml)")
    args = parser.parse_args()

    # Started at logon there is no console: pythonw has no stdout or stderr, so an
    # error would vanish and the dashboard would just not appear. With --log, both
    # go to a file, line-buffered so that a crash is not lost in a buffer.
    if args.log:
        log = Path(args.log)
        log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} dashboard starting")

    # Reading the configuration first: it decides which widgets exist and what the
    # colours are, and a mistake in it is reported before anything else happens.
    settings = config.load(args.config)
    # Imported only now: the colours are read from the configuration on import.
    from usb_dashboard.palette import BG
    from usb_dashboard import widgets
    if not 1 <= args.page <= len(settings.pages):
        raise SystemExit(f"--page must be between 1 and {len(settings.pages)}")
    dashboard = Dashboard(
        pages=[[widgets.create(widget) for widget in page.widgets] for page in settings.pages],
        switcher=PageSwitcher(len(settings.pages), args.page - 1),
        background=BG,
    )
    if args.preview:
        # No screen needed: draw once and save. Wait first, because rates (CPU,
        # network...) need two samples and the weather arrives from a thread.
        time.sleep(3)
        render(dashboard.pages[args.page - 1], BG).save(args.preview)
        return

    # Windows-only, hence imported here: the shortcuts are global, so they work
    # whichever program has the focus. The thread ends with the program.
    from usb_dashboard.hotkey_listener import HotkeyListener
    start_history(settings)
    bindings = hotkey_bindings(settings, dashboard.switcher)
    if bindings:
        HotkeyListener(bindings).start()

    try:
        supervise(dashboard, args, make_alert(args))
    except KeyboardInterrupt:
        pass  # Ctrl+C is the normal way to stop: no traceback


if __name__ == "__main__":
    main()
