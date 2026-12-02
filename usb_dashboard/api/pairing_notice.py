"""Show the pairing code on the computer while a device waits for it.

A device asks to pair (a button on its page). The code then appears in a notice on the
Windows desktop, the same kind of window as the "cannot connect to the USB display"
notice, and it disappears once the code is accepted, after its two minutes, or when
the request is cancelled.

As for the connection notice, this module only decides *when* to show and to hide: how
the notice is drawn is given as two functions (`show(text)`, `hide()`), so that the
logic can be tested without a display. Without a notice (--no-popup), the code goes to
the log instead.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from usb_dashboard.api import auth

CHECK_SECONDS = 1.0  # how often the state of the request is looked at


def notice_text(code: str, label: str) -> str:
    """What the notice says: the code, grouped in two halves, and who asked."""
    return f"Pairing code for a {label}: {code[:3]} {code[3:]}"


class PairingNotice:
    """Shows the notice while a request waits, and only then."""

    def __init__(self, pairing: auth.Pairing, show: Callable[[str], None],
                 hide: Callable[[], None]) -> None:
        self.pairing = pairing
        self._show, self._hide = show, hide
        # The text on display, or None when no notice is shown.
        self.text: str | None = None

    def tick(self) -> None:
        """Look at the request once: show its code, update it, or hide the notice."""
        pending = self.pairing.pending()
        if pending is None:
            if self.text is not None:
                self.text = None
                self._hide()
            return
        code, _seconds, label = pending
        text = notice_text(code, label)
        if text != self.text:
            self.text = text
            self._show(text)


def watch(pairing: auth.Pairing, show: Callable[[str], None],
          hide: Callable[[], None]) -> threading.Thread:
    """Start the thread that looks at the requests; it ends with the program."""
    notice = PairingNotice(pairing, show, hide)

    def loop() -> None:
        """Look at the request, then wait a moment, for ever."""
        while True:
            notice.tick()
            time.sleep(CHECK_SECONDS)

    thread = threading.Thread(target=loop, name="pairing-notice", daemon=True)
    thread.start()
    return thread
