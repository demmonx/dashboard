"""Tell the user, on the Windows desktop, that the dashboard lost its screen.

The daemon runs without a console (started at logon), so a screen that stops
answering is otherwise visible only as a frozen picture and a line in a log file.
This module decides *when* to warn: the notice appears at the first failure to
reach the screen and stays until the connection works again.

The notice only says that the screen cannot be reached. The technical detail of
the failure (the exception's message) is for the log file, where it is kept for
whoever investigates: on the desktop it would be long, in a language and a jargon
that the person looking at the screen does not need.

How the notice is drawn is not decided here: it is given a `popup` object with
`show(text)` and `hide()` (see popup.py for the real one, a small window in the
top-right corner). Keeping the two apart lets this logic be tested without a
display, and keeps the Windows-only window code tiny.
"""

from __future__ import annotations

from typing import Protocol

# What the notice says. Kept as a constant so that the wording is in one place.
LOST_TEXT = "Cannot connect to the USB display"


class Popup(Protocol):
    """What ConnectionAlert needs from a notice window."""

    def show(self, text: str) -> None:
        """Display (or update) the notice with this text."""

    def hide(self) -> None:
        """Remove the notice."""


class ConnectionAlert:
    """Shows the notice while the screen is unreachable, and only then.

    `lost()` is called at every failed attempt (every few seconds) and
    `restored()` once the screen answers; both are cheap and safe to repeat, so
    the daemon does not have to track the state itself.
    """

    def __init__(self, popup: Popup) -> None:
        self.popup = popup
        # The text on display, or None when no notice is shown. Remembering it is
        # what makes a failed attempt every 5 seconds not redraw the window.
        self.text: str | None = None

    def lost(self) -> None:
        """The screen could not be reached: show the notice (once, however often this is called)."""
        if self.text is None:
            self.text = LOST_TEXT
            self.popup.show(LOST_TEXT)

    def restored(self) -> None:
        """The screen answers again: remove the notice if there is one."""
        if self.text is not None:
            self.text = None
            self.popup.hide()
