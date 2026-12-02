"""Global keyboard shortcuts on Windows: call a function when a key combination is pressed.

"Global" means that the shortcut works whatever program has the focus, which is
what a dashboard shown on a second screen needs: the keyboard is used for
something else (a game, say) when the user wants to flip the page.

It uses the Windows RegisterHotKey function through ctypes, which needs no extra
package and no administrator rights. Windows delivers a WM_HOTKEY message to the
thread that registered the key, so registering and reading messages must happen
in the same thread: that is why this is a thread class that does both.

This module needs Windows and a message queue, so it is left out of the coverage
measurement (see .coveragerc). The parsing of shortcuts, which can be tested, is
in hotkeys.py.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from collections.abc import Callable
from ctypes import wintypes

from usb_dashboard.utils.hotkeys import parse_hotkey

WM_HOTKEY = 0x0312  # the message Windows posts when a registered key is pressed
# Do not repeat the action while the key is held down: one press, one page.
MOD_NOREPEAT = 0x4000


class HotkeyListener(threading.Thread):
    """Registers shortcuts and calls the matching function when one is pressed.

    `bindings` is a list of (shortcut text, function) pairs, for example
    [("ctrl+alt+right", switcher.next)]. A shortcut that cannot be registered
    (another program already uses it) is reported on stderr and skipped, so that
    the others keep working.
    """

    def __init__(self, bindings: list[tuple[str, Callable[[], None]]]) -> None:
        # A daemon thread: it dies with the program, so Ctrl+C is not held up by
        # this thread being stuck waiting for a message.
        super().__init__(name="hotkeys", daemon=True)
        self.bindings = bindings

    def run(self) -> None:
        """Register the shortcuts, then handle messages until the program ends."""
        # The registration happens here, in the thread's own run(), not in __init__:
        # Windows ties a hotkey to the thread that registers it.
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callbacks: dict[int, Callable[[], None]] = {}
        for number, (text, callback) in enumerate(self.bindings, start=1):
            modifiers, key = parse_hotkey(text)
            # `number` identifies the shortcut in the WM_HOTKEY message (wParam).
            if user32.RegisterHotKey(None, number, modifiers | MOD_NOREPEAT, key):
                callbacks[number] = callback
            else:
                print(f"warning: shortcut {text!r} is already used by another program",
                      file=sys.stderr)
        if not callbacks:
            return  # nothing to listen for: let the thread end
        message = wintypes.MSG()
        # GetMessageW blocks until a message arrives and returns 0 on WM_QUIT and
        # -1 on error; only positive values are real messages.
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and message.wParam in callbacks:
                callbacks[message.wParam]()
        for number in callbacks:
            user32.UnregisterHotKey(None, number)
