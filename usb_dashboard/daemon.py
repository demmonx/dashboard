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

The configuration file is watched while the daemon runs (see reload.py): an edit
is applied without a restart. The screen stays open; the pages, the colours and
the shortcuts are replaced (see ConfigReloader).

Third-party packages: pip install pyserial pillow psutil pycaw
"""

from __future__ import annotations

import argparse
import ctypes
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
from usb_dashboard.utils import logfile, platform_support
from usb_dashboard import reload as config_reload
from usb_dashboard.api import metrics_api, metrics_client, pairing_notice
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
    # Applies the edits of the configuration file between two refreshes; None: no watch.
    reloader: ConfigReloader | None = None


def build_dashboard(settings: config.Config, start: int) -> Dashboard:
    """The dashboard for a configuration, starting on page `start` (counted from 0).

    Used at start-up and by every reload, so that there is one way to build it. The
    widgets are created from the configuration: their state (a running timer, the
    headlines of a feed) starts again from scratch, which is the cost of a reload.
    """
    # Imported here, not at the top: the palette reads the colours from the
    # configuration when it is imported, so it must come after config.load (see main).
    from usb_dashboard import palette, widgets
    return Dashboard(
        pages=[[widgets.create(widget) for widget in page.widgets] for page in settings.pages],
        switcher=PageSwitcher(len(settings.pages), start),
        background=palette.BG,
    )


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


# The Windows message that ends a thread's message loop (see hotkey_listener.py).
WM_QUIT = 0x0012


def start_hotkeys(bindings: list[tuple[str, Callable[[], None]]]):
    """Start the shortcut thread for these bindings; None when there are none.

    Imported here, through the registry of the running system (see main). The thread ends with the program.
    """
    if not bindings:
        return None
    # The implementation of the running system: hotkey_listener (Windows) or
    # hotkey_listener_linux (X11). Both have the same interface.
    listener = platform_support.backend("hotkeys").HotkeyListener(bindings)
    listener.start()
    return listener


def stop_hotkeys(listener) -> None:
    """End the shortcut thread, which releases its shortcuts with it.

    The listener has no stop method: its thread sits in GetMessageW, which returns when
    the thread receives WM_QUIT, and then unregisters the shortcuts. The join makes sure
    they are free before a new listener registers them again (a shortcut still held by
    the old thread would be refused).
    """
    if listener is None or not listener.is_alive():
        return
    if platform_support.current_os() == platform_support.LINUX:
        # The X11 listener has a stop() that ungrabs the keys; it is joined like the other.
        listener.stop()
        listener.join(timeout=2.0)
        return
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostThreadMessageW(listener.native_id, WM_QUIT, 0, 0)
    listener.join(timeout=2.0)


def restart_hotkeys(old, bindings: list[tuple[str, Callable[[], None]]]):
    """Replace the shortcut thread: stop `old`, start one for `bindings` (or None)."""
    stop_hotkeys(old)
    return start_hotkeys(bindings)


def pause(dashboard: Dashboard, seconds: float, reloader: ConfigReloader | None = None) -> bool:
    """Sleep up to `seconds`, ending early on a page change or a reloaded configuration.

    Returns True when the configuration was reloaded: the picture then has to be
    compared in full at the next refresh. Without a reloader this is a plain wait,
    ended only by a page change, as before reloading existed.
    """
    if reloader is None:
        dashboard.switcher.wait(seconds)
        return False
    deadline = time.monotonic() + seconds
    while True:
        # Checked before sleeping: a file edited during the last refresh is applied now.
        if reloader.poll():
            return True
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        # Sleep only until the next look at the file, so that the check is not late.
        if dashboard.switcher.wait(min(left, reloader.watch.seconds_until_due())):
            return False


def page_interval(widgets: list[Widget], default: float) -> float:
    """The time to wait before the next refresh of a page.

    Usually the default; shorter while a widget of the page needs it (a running
    timer wants a refresh each second). The shortest request wins.
    """
    # Ask every widget of the page: most answer None, and only a running timer asks
    # for something. The result can only be shorter than the default, never longer.
    requests = [widget.refresh_seconds() for widget in widgets]
    return min([default, *[seconds for seconds in requests if seconds is not None]])


def start_metrics(url: str | None, lan: bool = False,
                  settings_path: Path | None = None,
                  port: int | None = None) -> metrics_api.MetricsServer | None:
    """Point the widgets at the metrics service: the one named by `url`, or one started here.

    Without a URL the service runs inside this process, on a free loopback port: the
    usual setup, with nothing to start beside the daemon. Returns that embedded
    server (to be kept alive), or None when an external service is used.
    """
    if url:
        metrics_client.configure(url, report=log)
        return None
    server = metrics_api.start_embedded(lan=lan, settings_path=settings_path, port=port)
    metrics_client.configure(server.url, report=log)
    return server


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


class ConfigReloader:
    """Applies an edited configuration file to the running dashboard, without a restart.

    The Dashboard object is kept, and so is the screen: run() goes on with the same
    object, whose pages, background and switcher are replaced here. The
    screen's own settings (port, brightness, interval, --full) and the metrics
    service's options are read once at start-up and are not reloaded.

    Widgets are rebuilt, so their state (a running timer, the headlines of a feed)
    restarts. The colours are changed with palette.apply, which rebinds the names
    that the modules imported. The shortcut thread is replaced, since its bindings
    are fixed when it registers them.
    """

    def __init__(self, watch: config_reload.ConfigWatch, dashboard: Dashboard, listener,
                 popup=None) -> None:
        """Watch the file of `watch`; `listener` is the shortcut thread now running (or None).

        `popup` is the notice window (or None): an invalid file is shown there in red, until a
        valid one is loaded.
        """
        self.watch = watch
        self.dashboard = dashboard
        self.listener = listener
        self.popup = popup
        # The notice currently shown, so that it is not redrawn at every check.
        self.notice: str | None = None

    def show_notice(self, text: str) -> None:
        """Show the red notice with `text`, once (the window is redrawn only when the text changes)."""
        if self.popup is not None and text != self.notice:
            self.notice = text
            self.popup.show(text)

    def clear_notice(self) -> None:
        """Remove the notice, if one is shown."""
        if self.popup is not None and self.notice is not None:
            self.notice = None
            self.popup.hide()

    def poll(self) -> bool:
        """Look at the file if a check is due, and apply it if it changed.

        Returns True when a new configuration was applied (the caller then redraws the
        whole picture). A refused file is logged, once per distinct content, and the
        dashboard keeps its previous configuration.
        """
        if not self.watch.due():
            return False
        outcome = config_reload.decide(self.watch, lambda: config.load(self.watch.path))
        self.watch.remember(outcome.checksum)
        if outcome.status == config_reload.REFUSED:
            log(outcome.message)
            self.show_notice(f"Configuration invalid: {outcome.message}")
            return False
        if outcome.status == config_reload.UNCHANGED:
            return False
        # A failure while building the new pages keeps the old ones: nothing has been
        # assigned yet when build_dashboard raises (see apply).
        try:
            self.apply(outcome.config)
        except Exception as error:  # noqa: BLE001  (any failure to build the new pages)
            log(f"configuration not applied, keeping the previous one: "
                f"{type(error).__name__}: {error}")
            return False
        log(outcome.message)
        self.clear_notice()
        return True

    def apply(self, settings: config.Config) -> None:
        """Make `settings` the configuration of the running dashboard."""
        # The page on screen is kept when the new configuration still has it.
        index = min(self.dashboard.switcher.index, len(settings.pages) - 1)
        # Built first, so that an error in the new pages leaves everything as it was.
        fresh = build_dashboard(settings, index)
        # Imported here, as in build_dashboard: the palette is updated, not re-imported.
        from usb_dashboard import palette
        palette.apply(settings.colors)
        self.dashboard.pages = fresh.pages
        self.dashboard.background = fresh.background
        self.dashboard.switcher = fresh.switcher
        # The old shortcut thread is stopped before the new one registers the same keys.
        self.listener = restart_hotkeys(self.listener, hotkey_bindings(settings, fresh.switcher))


def run(dashboard: Dashboard, args, on_connected: Callable[[], None] | None = None) -> None:
    """Open the screen and update it until an error occurs.

    `args` carries the command-line options (port, brightness...). It only returns
    by raising: an unplugged screen gives a SerialException. `on_connected` is called
    once the screen answers, so that the caller can tell a screen that never worked
    from one that worked for hours and then went away. The dashboard's reloader, if
    any, applies the edits of the configuration file between two refreshes.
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
        updates = 0
        while True:
            started = time.monotonic()
            # --full: always send everything, as a workaround if partial updates
            # ever misbehave on a given screen.
            try:
                previous, shown = refresh(screen, dashboard, previous, args.full)
            except (SerialException, OSError) as error:
                # How far the link got: a failure right after the start points at the
                # screen, one after many updates at a particular picture.
                log(f"screen write failed after {updates} updates: {error}")
                raise
            updates += 1
            # Sleep for what is left of the interval, so that the period stays
            # constant whether sending took 50 ms or 2 s. The sleep ends early if
            # a shortcut changes the page, so the key press is answered at once.
            interval = page_interval(dashboard.pages[shown], args.interval)
            pause(dashboard, max(0.0, interval - (time.monotonic() - started)), dashboard.reloader)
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


def make_popup(args):
    """The desktop notice window (started), or None if turned off (--no-popup).

    The same window shows the screen's connection problems and the pairing codes.
    """
    if args.no_popup:
        return None
    # Imported here: the window is Windows-only, and a run with --no-popup or --preview
    # does not need it.
    popup = platform_support.backend("popup").CornerPopup()
    popup.start()
    return popup


def pairing_show(popup):
    """The function that shows a pairing code: a blue notice, or the log without a window.

    The connection alert is not this: it keeps the window's default red.
    """
    if popup is None:
        return lambda text: log(f"pairing: {text}")
    # Imported with the window (see make_popup): the colour is a constant of popup.py.
    pairing_background = platform_support.backend("popup").PAIRING_BACKGROUND
    return lambda text: popup.show(text, pairing_background)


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
    parser.add_argument("--config", metavar="JSON",
                        help="configuration file (default: config.json)")
    parser.add_argument("--metrics-url", metavar="URL",
                        help="read the figures from this metrics service (see "
                             "python -m usb_dashboard.api.metrics_api); by default the "
                             "service runs inside this program")
    parser.add_argument("--metrics-port", type=int, metavar="PORT",
                        help=f"port of the service that runs inside this program (default "
                             f"{metrics_api.DEFAULT_PORT} with --lan, a free one otherwise)")
    parser.add_argument("--lan", action="store_true",
                        help="when the service runs inside this program, let phones and "
                             "tablets reach it on the local network (phones pair with a code)")
    args = parser.parse_args()
    # The system is detected once, here at start-up: every part that differs between
    # systems (the sensors, the audio, the notice, the shortcuts) is then chosen by it.
    platform_support.current_os()

    # Started at logon there is no console: pythonw has no stdout or stderr, so an
    # error would vanish and the dashboard would just not appear. With --log, both
    # go to a file, line-buffered so that a crash is not lost in a buffer.
    if args.log:
        log = Path(args.log)
        # A log more than a week old is removed first, so that the file does not grow for ever.
        logfile.prune(log)
        log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} dashboard starting")

    # The file that is watched for changes: the one config.load reads. Its checksum is
    # taken BEFORE the file is read, so that an edit made while loading is seen by the
    # first check, rather than missed.
    watched = Path(args.config) if args.config else config.default_path()
    watch = config_reload.ConfigWatch(watched)
    watch.remember(config_reload.checksum(watched))
    # Reading the configuration first: it decides which widgets exist and what the
    # colours are, and a mistake in it is reported before anything else happens. A
    # missing default file gives the defaults (config.load(None)), as before.
    settings = config.load(watched if watched.exists() else args.config)
    if not 1 <= args.page <= len(settings.pages):
        raise SystemExit(f"--page must be between 1 and {len(settings.pages)}")
    # Before the widgets exist: they ask the service for their figures from the start.
    # The embedded server needs no reference kept: its thread holds it while it runs.
    embedded = start_metrics(args.metrics_url, lan=args.lan, settings_path=args.config,
                             port=args.metrics_port)
    dashboard = build_dashboard(settings, args.page - 1)
    if args.preview:
        # No screen needed: draw once and save. Wait first, because rates (CPU,
        # network...) need two samples and the weather arrives from a thread.
        time.sleep(3)
        render(dashboard.pages[args.page - 1], dashboard.background).save(args.preview)
        return

    # The shortcuts are global, so they work whichever program has the focus. The thread
    # ends with the program, or is replaced when the configuration is reloaded.
    listener = start_hotkeys(hotkey_bindings(settings, dashboard.switcher))

    popup = make_popup(args)
    # A pairing code goes to the notice window (in blue), or to the log without one (--no-popup).
    show = pairing_show(popup)
    hide = popup.hide if popup is not None else (lambda: None)
    if embedded is not None:
        pairing_notice.watch(embedded.api.pairing, show, hide)

    # The reloader is kept by the dashboard: run() checks the file between two refreshes.
    dashboard.reloader = ConfigReloader(watch, dashboard, listener, popup=popup)
    try:
        supervise(dashboard, args, ConnectionAlert(popup) if popup is not None else None)
    except KeyboardInterrupt:
        pass  # Ctrl+C is the normal way to stop: no traceback


if __name__ == "__main__":
    main()
