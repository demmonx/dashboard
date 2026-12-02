"""Tests of the Linux shortcut listener: the X11 translation, the event dispatch and the grab.

No X server is opened. The key translation and the dispatch are pure functions and
are tested directly. The thread's run() is tested with python-xlib replaced by a fake
package, which records the grabs and the ungrabs. The real grab is NOT tested here:
it has to be checked on a Linux desktop with an X11 session.
"""

import io
import sys
import threading
import unittest
from unittest import mock

from usb_dashboard import hotkey_listener_linux as listener_linux
from usb_dashboard.utils.hotkeys import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN

X_SHIFT, X_LOCK, X_CONTROL, X_MOD1, X_MOD2, X_MOD4 = 0x01, 0x02, 0x04, 0x08, 0x10, 0x40


class KeysymTest(unittest.TestCase):
    """The names of the keys in X11's terms (keysyms)."""

    def test_named_keys(self):
        """The arrows, the page keys and the others, as X11 names them."""
        expected = {"left": "Left", "right": "Right", "up": "Up", "down": "Down",
                    "pageup": "Prior", "pagedown": "Next", "home": "Home", "end": "End",
                    "insert": "Insert", "delete": "Delete", "space": "space", "tab": "Tab"}
        for key, keysym in expected.items():
            with self.subTest(key=key):
                self.assertEqual(listener_linux.keysym_name(key), keysym)

    def test_letters_and_digits_are_their_own_keysyms(self):
        """a is the keysym "a", 5 is "5"."""
        self.assertEqual(listener_linux.keysym_name("a"), "a")
        self.assertEqual(listener_linux.keysym_name("5"), "5")

    def test_function_keys(self):
        """f1 to f24 are F1 to F24."""
        self.assertEqual(listener_linux.keysym_name("f1"), "F1")
        self.assertEqual(listener_linux.keysym_name("f24"), "F24")

    def test_unknown_keys_are_refused(self):
        """A function key that does not exist, or an unknown word: ValueError."""
        for key in ("f25", "f0", "launch", "$"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                listener_linux.keysym_name(key)


class ModifierTest(unittest.TestCase):
    """The modifiers of hotkeys.py (the Windows bits) become X11 masks."""

    def test_each_modifier(self):
        """Alt is Mod1, Control is Control, Shift is Shift, Win is Mod4 (Super)."""
        self.assertEqual(listener_linux.modifier_mask(MOD_ALT), X_MOD1)
        self.assertEqual(listener_linux.modifier_mask(MOD_CONTROL), X_CONTROL)
        self.assertEqual(listener_linux.modifier_mask(MOD_SHIFT), X_SHIFT)
        self.assertEqual(listener_linux.modifier_mask(MOD_WIN), X_MOD4)

    def test_several_modifiers_are_combined(self):
        """ctrl+alt is the two masks together."""
        self.assertEqual(listener_linux.modifier_mask(MOD_CONTROL | MOD_ALT), X_CONTROL | X_MOD1)

    def test_no_modifier_is_no_mask(self):
        """Nothing set: 0."""
        self.assertEqual(listener_linux.modifier_mask(0), 0)


class TranslateTest(unittest.TestCase):
    """A shortcut text becomes (mask, keysym), through the same parser as on Windows."""

    def test_a_shortcut_is_translated(self):
        """ctrl+alt+right: Control and Alt, the Right key."""
        self.assertEqual(listener_linux.translate("ctrl+alt+right"),
                         (X_CONTROL | X_MOD1, "Right"))

    def test_case_and_the_control_alias_do_not_matter(self):
        """Control, CTRL and ctrl are the same."""
        self.assertEqual(listener_linux.translate("Control+SHIFT+F5"),
                         (X_CONTROL | X_SHIFT, "F5"))

    def test_the_win_key_is_super(self):
        """win+space: Mod4 and the space bar."""
        self.assertEqual(listener_linux.translate("win+space"), (X_MOD4, "space"))

    def test_a_shortcut_without_a_modifier_is_refused(self):
        """A bare key would steal it from every program: the parser refuses it."""
        with self.assertRaises(ValueError):
            listener_linux.translate("a")

    def test_an_unknown_key_is_refused(self):
        """A key the table does not know: ValueError with the key in the message."""
        with self.assertRaises(ValueError):
            listener_linux.translate("ctrl+alt+launch")


class DispatchTest(unittest.TestCase):
    """Which function a key event calls."""

    def setUp(self):
        """One binding: ctrl+alt+right on key code 114."""
        self.calls = []
        self.callbacks = {(114, X_CONTROL | X_MOD1): lambda: self.calls.append("next")}

    def test_a_press_of_a_bound_key_gives_its_function(self):
        """KeyPress with the right key and modifiers: the function."""
        callback = listener_linux.dispatch(listener_linux.KEY_PRESS, 114,
                                           X_CONTROL | X_MOD1, self.callbacks)
        callback()
        self.assertEqual(self.calls, ["next"])

    def test_caps_lock_and_num_lock_do_not_stop_it(self):
        """Lock states in the event's state are ignored."""
        state = X_CONTROL | X_MOD1 | X_LOCK | X_MOD2
        self.assertIsNotNone(listener_linux.dispatch(listener_linux.KEY_PRESS, 114, state,
                                                     self.callbacks))

    def test_a_release_or_another_key_is_ignored(self):
        """KeyRelease (3), another key, or the modifiers missing: None."""
        self.assertIsNone(listener_linux.dispatch(3, 114, X_CONTROL | X_MOD1, self.callbacks))
        self.assertIsNone(listener_linux.dispatch(listener_linux.KEY_PRESS, 115,
                                                  X_CONTROL | X_MOD1, self.callbacks))
        self.assertIsNone(listener_linux.dispatch(listener_linux.KEY_PRESS, 114, X_CONTROL,
                                                  self.callbacks))

    def test_strip_locks_keeps_the_other_modifiers(self):
        """Only CapsLock and NumLock are removed from a state."""
        self.assertEqual(listener_linux.strip_locks(X_SHIFT | X_LOCK | X_MOD2), X_SHIFT)


class ServeTest(unittest.TestCase):
    """The event loop, with a fake display and select() replaced."""

    class FakeEvent:
        """A key event as python-xlib gives it."""

        def __init__(self, event_type, detail, state):
            """The type, the key code and the modifier state."""
            self.type, self.detail, self.state = event_type, detail, state

    def test_pressed_keys_are_dispatched_until_stop(self):
        """Each press of a bound key calls its function; the loop ends when stop is set."""
        stop = threading.Event()
        events = [self.FakeEvent(listener_linux.KEY_PRESS, 114, X_CONTROL | X_MOD1),
                  self.FakeEvent(listener_linux.KEY_PRESS, 999, 0)]
        calls = []

        class Display:
            """Hands out the events, then asks the loop to stop."""

            def fileno(self):
                """A placeholder descriptor: select() is replaced below."""
                return 3

            def pending_events(self):
                """How many events are waiting."""
                return len(events)

            def next_event(self):
                """The next event; stops the loop after the last one."""
                event = events.pop(0)
                if not events:
                    stop.set()
                return event

        callbacks = {(114, X_CONTROL | X_MOD1): lambda: calls.append("next")}
        with mock.patch.object(listener_linux.select, "select", return_value=([], [], [])):
            listener_linux.serve(Display(), callbacks, stop)
        self.assertEqual(calls, ["next"])

    def test_a_stop_already_requested_ends_at_once(self):
        """With stop set before, the display is not read at all."""
        stop = threading.Event()
        stop.set()
        display = mock.MagicMock()
        listener_linux.serve(display, {}, stop)
        display.next_event.assert_not_called()


class FakeXlib:
    """The python-xlib modules, replaced: they record the grabs and the ungrabs."""

    def __init__(self, keycode=24, display_error=None):
        """The key code the keyboard gives for every keysym, or an error opening the display."""
        self.root = mock.MagicMock(name="root")
        self.connection = mock.MagicMock(name="display")
        self.connection.screen.return_value.root = self.root
        self.connection.keysym_to_keycode.return_value = keycode
        self.xlib = mock.MagicMock(name="Xlib")
        self.xlib.display.Display.return_value = self.connection
        if display_error:
            self.xlib.display.Display.side_effect = display_error
        self.xlib.XK.string_to_keysym.return_value = 1234
        self.modules = {"Xlib": self.xlib, "Xlib.X": self.xlib.X, "Xlib.XK": self.xlib.XK,
                        "Xlib.display": self.xlib.display}


class RunTest(unittest.TestCase):
    """The thread: grab the keys, serve, then ungrab and close (python-xlib faked)."""

    def run_with(self, fake, bindings, stop_first=True):
        """Run the listener's thread body with the fake X library; return the listener."""
        listener = listener_linux.HotkeyListener(bindings)
        if stop_first:
            listener.stop()  # the loop ends at once: only the grab and release happen
        with mock.patch.dict(sys.modules, fake.modules):
            listener.run()
        return listener

    def test_each_shortcut_is_grabbed_with_and_without_the_locks(self):
        """Four grabs per shortcut (CapsLock and NumLock on or off), then released again."""
        fake = FakeXlib(keycode=24)
        self.run_with(fake, [("ctrl+alt+right", mock.Mock())])
        grabs = fake.root.grab_key.call_args_list
        self.assertEqual(len(grabs), len(listener_linux.LOCK_VARIANTS))
        masks = {call.args[1] for call in grabs}
        self.assertEqual(masks, {X_CONTROL | X_MOD1 | lock for lock in listener_linux.LOCK_VARIANTS})
        self.assertEqual(fake.root.ungrab_key.call_count, len(listener_linux.LOCK_VARIANTS))
        fake.connection.close.assert_called_once()

    def test_a_shortcut_the_keyboard_lacks_is_skipped(self):
        """No key code for the keysym: a warning, nothing grabbed."""
        fake = FakeXlib(keycode=0)
        with mock.patch("sys.stderr", new=io.StringIO()) as errors:
            self.run_with(fake, [("ctrl+alt+right", mock.Mock())])
        fake.root.grab_key.assert_not_called()
        self.assertIn("no such key", errors.getvalue())

    def test_an_invalid_shortcut_is_skipped_and_the_others_kept(self):
        """A text the parser refuses is reported; the valid one is grabbed."""
        fake = FakeXlib(keycode=24)
        with mock.patch("sys.stderr", new=io.StringIO()) as errors:
            self.run_with(fake, [("a", mock.Mock()), ("ctrl+alt+left", mock.Mock())])
        self.assertIn("invalid shortcut 'a'", errors.getvalue())
        self.assertEqual(len(fake.root.grab_key.call_args_list), len(listener_linux.LOCK_VARIANTS))

    def test_no_display_means_no_shortcuts(self):
        """No X server: the thread gives up with a warning, and grabs nothing."""
        fake = FakeXlib(display_error=RuntimeError("cannot open display"))
        with mock.patch("sys.stderr", new=io.StringIO()) as errors:
            self.run_with(fake, [("ctrl+alt+right", mock.Mock())])
        fake.root.grab_key.assert_not_called()
        self.assertIn("no X11 display", errors.getvalue())

    def test_the_loop_runs_until_stop(self):
        """Not stopped beforehand: the loop is served (here replaced) and the keys released."""
        fake = FakeXlib(keycode=24)
        listener = listener_linux.HotkeyListener([("ctrl+alt+right", mock.Mock())])
        with mock.patch.object(listener_linux, "serve") as serve, \
                mock.patch.dict(sys.modules, fake.modules):
            listener.run()
        serve.assert_called_once()
        self.assertIs(serve.call_args[0][2], listener._stop)
        fake.connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
