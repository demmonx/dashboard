"""The notice on Linux: a persistent desktop notification, through the freedesktop service.

This is the Linux implementation of the "popup" part (see platform_support.py). The
Windows one (popup.py) draws its own window; here the desktop's notification service
does the drawing, which GNOME and KDE both provide on D-Bus
(org.freedesktop.Notifications). The commands used:

- `notify-send -p -r ID -u critical -t 0 ...` shows the notice, prints its id (-p)
  and replaces the notice with that id (-r) when it is shown again. Urgency critical
  and an expire time of 0 keep it on screen until it is hidden, like the Windows notice.
- `gdbus call ... CloseNotification ID` removes it (hide).

Limits, which are the notification service's and not this module's:
- The background colour cannot be set: the notice keeps the desktop's own look. The
  colours (red for a connection problem, blue for a pairing code) are therefore only
  visible on Windows; the words of the notice still tell the two kinds apart. The
  `background` argument is accepted for the same interface and ignored.
- It never takes the keyboard focus (the notification service does not activate
  windows), but it is not placed in a corner: the desktop chooses the place.

The tests replace the command runner. Nothing here has been run on a real Linux
desktop by the tests.
"""

from __future__ import annotations

import subprocess
import sys
import threading

TITLE = "USB Dashboard"
SERVICE = "org.freedesktop.Notifications"
OBJECT_PATH = "/org/freedesktop/Notifications"
# Kept for the same names as on Windows (the daemon asks for the pairing colour). The
# notification service ignores colours, so these values are not drawn here.
BACKGROUND = "#b3261e"
PAIRING_BACKGROUND = "#1f5fa8"


class CornerPopup:
    """The notice: show(text) and hide(), from any thread. Same interface as popup.CornerPopup.

    `run` runs a command and returns its result (subprocess.run in production). A
    missing notify-send or gdbus is reported once on stderr; the program keeps going
    without the notice, as it does without the Windows window.
    """

    def __init__(self, run=subprocess.run) -> None:
        self._run = run
        self._lock = threading.Lock()
        self._id: int | None = None  # the id of the notice on screen, if any
        self._reported = False

    def start(self) -> None:
        """Nothing to start: each change runs a command. Kept for the window's interface."""

    def show(self, text: str, background: str | None = None) -> None:
        """Show the notice with `text`, or replace the text of the one on screen.

        `background` is ignored: the notification service has no colour setting.
        """
        command = ["notify-send", "--print-id", "--urgency=critical", "--expire-time=0",
                   f"--app-name={TITLE}"]
        with self._lock:
            if self._id is not None:
                command.append(f"--replace-id={self._id}")
            command += [TITLE, text]
            try:
                result = self._run(command, capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.SubprocessError) as error:
                self._report(f"notice not shown ({error}); install libnotify (notify-send)")
                return
            printed = result.stdout.strip() if result.stdout else ""
            if result.returncode == 0 and printed.isdigit():
                self._id = int(printed)

    def hide(self) -> None:
        """Remove the notice from the screen, if one is shown."""
        with self._lock:
            if self._id is None:
                return
            command = ["gdbus", "call", "--session", "--dest", SERVICE,
                       "--object-path", OBJECT_PATH, "--method",
                       f"{SERVICE}.CloseNotification", str(self._id)]
            try:
                self._run(command, capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.SubprocessError) as error:
                self._report(f"notice not removed ({error})")
            self._id = None

    def _report(self, message: str) -> None:
        """Say a problem once on stderr (the log of the daemon), not at each refresh."""
        if not self._reported:
            self._reported = True
            print(f"warning: {message}", file=sys.stderr)
