"""Tell the user, on the Windows desktop, that the dashboard lost its screen.

The daemon runs without a console (started at logon), so a screen that stops
answering is otherwise visible only as a frozen picture and a line in a log file.
This module decides *when* to warn: the notice appears at the first failure to
reach the screen and stays until the connection works again.

How the notice is drawn is not decided here: it is given a `popup` object with
`show(text)` and `hide()` (see popup.py for the real one, a small window in the
top-right corner). Keeping the two apart lets this logic be tested without a
display, and keeps the Windows-only window code tiny.
"""

from __future__ import annotations

from typing import Protocol

# What the notice says. Kept as constants so that the wording is in one place.
LOST_TEXT = "Connection lost with the USB display"
RETRY_TEXT = "Trying to reconnect..."
# Characters of the error shown under the headline. The notice wraps long text on
# its own, so this is only a safety cap against absurdly long messages: Windows
# errors (about 170 characters with their French text) must be readable in full.
MAX_REASON = 240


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

    def lost(self, reason: str = "") -> None:
        """The screen could not be reached: show the notice, or update its reason."""
        # The reason (e.g. "Write timeout") helps tell a cable problem from a
        # busy port, so it goes under the headline when there is one. Only an
        # absurdly long message is cut, so that the notice stays a notice.
        if len(reason) > MAX_REASON:
            reason = reason[:MAX_REASON - 3] + "..."
        text = f"{LOST_TEXT}\n{reason}\n{RETRY_TEXT}" if reason else f"{LOST_TEXT}\n{RETRY_TEXT}"
        if text != self.text:
            self.text = text
            self.popup.show(text)

    def restored(self) -> None:
        """The screen answers again: remove the notice if there is one."""
        if self.text is not None:
            self.text = None
            self.popup.hide()
