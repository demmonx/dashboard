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
from datetime import datetime
from pathlib import Path
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from usb_dashboard import config
from usb_dashboard import layout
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

# Five seconds is a compromise: often enough that a usage figure feels live, and
# rare enough that the serial link (the bottleneck) is mostly idle.
REFRESH_SECONDS = 5.0
WAIT_SECONDS = 10  # between two attempts to open the screen, with --wait


@dataclass
class Dashboard:
    """What the daemon shows: the pages, how to update them, and which is current."""

    pages: list[list[Widget]]  # the widgets of each page
    bands: list[list[tuple[int, int]]]  # per page: the strips compared between refreshes
    switcher: PageSwitcher  # the current page, changed by the keyboard shortcuts
    background: str  # the screen's background colour


def render(widgets: list[Widget], background: str) -> Image.Image:
    """Read fresh data, draw each widget in its own image and place it on the screen."""
    image = Image.new("RGB", (WIDTH, HEIGHT), background)
    for widget in widgets:
        widget.update()
        # Each widget draws with (0, 0) at its own corner and cannot paint outside
        # its rectangle, which is what lets the user move widgets around freely.
        piece = Image.new("RGB", widget.size, background)
        widget.draw(ImageDraw.Draw(piece))
        image.paste(piece, widget.position)
    return image


def hotkey_bindings(settings: config.Config,
                    switcher: PageSwitcher) -> list[tuple[str, Callable[[], None]]]:
    """The (shortcut, function) pairs to listen for, from the configuration.

    The functions only change the page: drawing stays in the main thread, which
    the switcher wakes up.
    """
    # The configured actions and what each one does to the switcher.
    actions = {"next_page": switcher.next, "previous_page": switcher.previous}
    bindings = [(settings.hotkeys[action], function) for action, function in actions.items()
                if settings.hotkeys.get(action)]
    for index, page in enumerate(settings.pages):
        if page.hotkey:
            # "index=index" captures this page's number: a plain closure would see
            # the last value of the loop for every page.
            bindings.append((page.hotkey, lambda index=index: switcher.go(index)))
    return bindings


def refresh(screen: Screen, dashboard: Dashboard, previous: Image.Image, shown: int,
            full: bool = False) -> tuple[Image.Image, int]:
    """Draw the current page and send what changed; return the image and the page shown.

    `previous` is the picture the screen shows and `shown` the page it came from.
    After a page change anything can differ, so the whole height is compared then;
    otherwise only the page's own bands are. `full` sends everything regardless.
    """
    # Read the page once: a shortcut may change it while we draw, and the picture
    # and the comparison below must agree on which page this refresh is about.
    index = dashboard.switcher.index
    image = render(dashboard.pages[index], dashboard.background)
    if full:
        boxes = [(0, 0, WIDTH, HEIGHT)]
    else:
        # A different page may have changed anywhere, in areas that the new page's
        # bands do not cover (where a widget of the old page was, for instance).
        bands = [(0, HEIGHT)] if index != shown else dashboard.bands[index]
        boxes = changed_boxes(previous, image, bands)
    for box in boxes:
        screen.show(image.crop(box), box[0], box[1])
    return image, index


def run(dashboard: Dashboard, args) -> None:
    """Open the screen and update it until an error occurs.

    `args` carries the command-line options (port, brightness...). It only returns
    by raising: an unplugged screen gives a SerialException.
    """
    screen = Screen(args.port or find_port())
    try:
        screen.set_brightness(args.brightness)
        # The first image goes out whole, since the screen shows whatever was
        # there before (the other program's picture, or nothing).
        shown = dashboard.switcher.index
        previous = render(dashboard.pages[shown], dashboard.background)
        screen.show(previous)
        while True:
            started = time.monotonic()
            # --full: always send everything, as a workaround if partial updates
            # ever misbehave on a given screen.
            previous, shown = refresh(screen, dashboard, previous, shown, args.full)
            # Sleep for what is left of the interval, so that the period stays
            # constant whether sending took 50 ms or 2 s. The sleep ends early if
            # a shortcut changes the page, so the key press is answered at once.
            dashboard.switcher.wait(max(0.0, args.interval - (time.monotonic() - started)))
    finally:
        # Free the serial port even on an error: Windows would otherwise keep it
        # busy until the process exits, and the --wait loop could not reopen it.
        screen.close()


def main() -> None:
    """Parse the command line, load the configuration and run until interrupted."""
    parser = argparse.ArgumentParser(description="PC dashboard on the 3.5-inch USB screen.")
    parser.add_argument("--port", help="serial port (detected if omitted), e.g. COM3")
    parser.add_argument("--brightness", type=int, default=60, help="0 to 100")
    parser.add_argument("--interval", type=float, default=REFRESH_SECONDS,
                        help="seconds between two updates (default 5)")
    parser.add_argument("--full", action="store_true",
                        help="send the whole screen every time (slower)")
    parser.add_argument("--wait", action="store_true",
                        help="wait for the screen if it is missing or busy, and reconnect "
                             "if it is unplugged (for start-up)")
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
        # The bands depend only on the layout, so they are worked out once per page.
        bands=[layout.bands(page.boxes()) for page in settings.pages],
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
    bindings = hotkey_bindings(settings, dashboard.switcher)
    if bindings:
        HotkeyListener(bindings).start()

    try:
        # The outer loop only matters with --wait: it reopens the screen after
        # each failure. Without it, the first error ends the program.
        while True:
            try:
                run(dashboard, args)
            except (ScreenError, SerialException):
                if not args.wait:
                    raise
                time.sleep(WAIT_SECONDS)  # screen missing, busy or unplugged
    except KeyboardInterrupt:
        pass  # Ctrl+C is the normal way to stop: no traceback


if __name__ == "__main__":
    main()
