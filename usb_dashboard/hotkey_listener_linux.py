"""Global keyboard shortcuts on Linux (X11): grabbed on the root window with python-xlib.

This is the Linux implementation of the "hotkeys" part (see platform_support.py). It
has the same interface as hotkey_listener.HotkeyListener (a thread built from a list
of (shortcut text, function) pairs), and it reads the same shortcut text through the
same parser (hotkeys.py). Only the translation to X11 is new: the modifier bits and
the key names become X11 masks and keysyms, and each shortcut is grabbed with
XGrabKey on the root window, so the keys work whatever program has the focus.

Requirements: an X11 session (not Wayland, where global shortcuts are not allowed to
programs) and the python-xlib package, imported only here so that Windows never needs it.

Known limits of this implementation:
- The grab is made once, at start-up: a shortcut that another program already grabbed
  is refused by X and reported on stderr; the others keep working.
- Each shortcut is grabbed with and without CapsLock and NumLock, so that it works
  whatever their state.
- Nothing here has been run on a real X server: the tests fake python-xlib, and the
  grab itself, the event loop and the ungrab are unverified until run on Linux.
"""

from __future__ import annotations

import select
import sys
import threading
from collections.abc import Callable

from usb_dashboard.utils.hotkeys import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, _split

# X11 modifier masks (X.h). Lock is CapsLock, Mod2 is NumLock on the usual keymaps.
X_SHIFT, X_LOCK, X_CONTROL, X_MOD1, X_MOD2, X_MOD4 = 0x01, 0x02, 0x04, 0x08, 0x10, 0x40
KEY_PRESS = 2  # the event type of a key press (X.KeyPress)
# The modifier bits of hotkeys.py (the Windows values) and their X11 masks.
MODIFIER_TO_X = {MOD_ALT: X_MOD1, MOD_CONTROL: X_CONTROL, MOD_SHIFT: X_SHIFT, MOD_WIN: X_MOD4}
# Locks that must not stop a shortcut: each combination is grabbed as well.
LOCK_VARIANTS = (0, X_LOCK, X_MOD2, X_LOCK | X_MOD2)
# The keysym (X11's name for a key) of each named key of hotkeys.KEYS. Letters and
# digits are their own keysyms (the lower-case letter, the digit); F1..F24 are "F1"...
NAMED_KEYSYMS = {"left": "Left", "up": "Up", "right": "Right", "down": "Down",
                 "pageup": "Prior", "pagedown": "Next", "end": "End", "home": "Home",
                 "insert": "Insert", "delete": "Delete", "space": "space", "tab": "Tab"}


def keysym_name(key: str) -> str:
    """The X11 keysym name of a key as written in a shortcut ("right" -> "Right", "f5" -> "F5").

    Raises ValueError for a key this table does not know.
    """
    if key in NAMED_KEYSYMS:
        return NAMED_KEYSYMS[key]
    if len(key) == 1 and key.isalnum():
        return key  # "a" and "5" are the keysyms of the letter and the digit
    if key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return "F" + key[1:]
    raise ValueError(f"no X11 key for {key!r}")


def modifier_mask(modifiers: int) -> int:
    """The X11 modifier mask for the Windows-style modifier bits of hotkeys.py."""
    mask = 0
    for bit, x_mask in MODIFIER_TO_X.items():
        if modifiers & bit:
            mask |= x_mask
    return mask


def translate(text: str) -> tuple[int, str]:
    """(X11 modifier mask, keysym name) for a shortcut text, through the usual parser.

    Raises ValueError for a shortcut the parser or the key table refuses.
    """
    modifiers, key = _split(text)
    return modifier_mask(modifiers), keysym_name(key)


def strip_locks(state: int) -> int:
    """The modifier state of a key event without CapsLock and NumLock, which do not matter."""
    return state & ~(X_LOCK | X_MOD2)


def dispatch(event_type: int, keycode: int, state: int,
             callbacks: dict[tuple[int, int], Callable[[], None]]) -> Callable[[], None] | None:
    """The function bound to this key press, or None (not a press, or not one of ours)."""
    if event_type != KEY_PRESS:
        return None
    return callbacks.get((keycode, strip_locks(state)))


def serve(display, callbacks: dict, stop: threading.Event, poll: float = 0.2) -> None:
    """Read the key events of `display` until `stop` is set, calling the matching functions.

    The loop waits on the connection with select() for at most `poll` seconds, so that
    a stop request is seen promptly even when no key is pressed.
    """
    while not stop.is_set():
        select.select([display.fileno()], [], [], poll)
        while display.pending_events():
            event = display.next_event()
            callback = dispatch(event.type, event.detail, event.state, callbacks)
            if callback is not None:
                callback()


class HotkeyListener(threading.Thread):
    """Grabs the shortcuts and calls the matching function when one is pressed.

    Same interface as hotkey_listener.HotkeyListener: `bindings` is a list of (shortcut
    text, function) pairs. A shortcut that cannot be grabbed is reported on stderr and
    skipped. stop() ends the thread, which ungrabs the keys and closes the display.
    """

    def __init__(self, bindings: list[tuple[str, Callable[[], None]]]) -> None:
        super().__init__(name="hotkeys", daemon=True)
        self.bindings = bindings
        self._stop = threading.Event()

    def stop(self) -> None:
        """Ask the thread to end; it releases the shortcuts on its way out."""
        self._stop.set()

    def run(self) -> None:
        """Open the display, grab the shortcuts, serve them until stop(), then release them."""
        # Imported here: python-xlib is an optional Linux package, and only this thread needs it.
        from Xlib import X, XK, display as xdisplay

        try:
            connection = xdisplay.Display()
        except Exception as error:  # noqa: BLE001  (no X server: no global shortcuts)
            print(f"warning: no X11 display, shortcuts disabled ({error})", file=sys.stderr)
            return
        root = connection.screen().root
        callbacks: dict[tuple[int, int], Callable[[], None]] = {}
        grabbed: list[tuple[int, int]] = []
        for text, callback in self.bindings:
            try:
                mask, name = translate(text)
            except ValueError as error:
                print(f"warning: {error}", file=sys.stderr)
                continue
            keycode = connection.keysym_to_keycode(XK.string_to_keysym(name))
            if not keycode:
                print(f"warning: shortcut {text!r}: this keyboard has no such key", file=sys.stderr)
                continue
            for lock in LOCK_VARIANTS:
                root.grab_key(keycode, mask | lock, True, X.GrabModeAsync, X.GrabModeAsync)
            grabbed.append((keycode, mask))
            callbacks[(keycode, mask)] = callback
        connection.sync()
        try:
            if callbacks:
                serve(connection, callbacks, self._stop)
        finally:
            for keycode, mask in grabbed:
                for lock in LOCK_VARIANTS:
                    root.ungrab_key(keycode, mask | lock)
            connection.flush()
            connection.close()
