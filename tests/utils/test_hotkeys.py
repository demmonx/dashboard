"""Tests of the keyboard shortcut parser."""

import unittest

from usb_dashboard.utils import hotkeys
from usb_dashboard.utils.hotkeys import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN


class ParseTest(unittest.TestCase):
    """parse_hotkey(): from text to the numbers Windows wants."""

    def test_modifiers_and_key(self):
        """The usual case: two modifiers and a named key."""
        self.assertEqual(hotkeys.parse_hotkey("ctrl+alt+right"),
                         (MOD_CONTROL | MOD_ALT, 0x27))

    def test_case_and_spaces_do_not_matter(self):
        """People type shortcuts by hand: capitals and spaces must be tolerated."""
        self.assertEqual(hotkeys.parse_hotkey(" Ctrl + ALT + Right "),
                         hotkeys.parse_hotkey("ctrl+alt+right"))

    def test_control_is_an_alias_of_ctrl(self):
        """Both spellings are common, so both are accepted."""
        self.assertEqual(hotkeys.parse_hotkey("control+x"), hotkeys.parse_hotkey("ctrl+x"))

    def test_all_the_modifiers(self):
        """Each modifier sets its own bit in the mask."""
        modifiers, _ = hotkeys.parse_hotkey("ctrl+alt+shift+win+a")
        self.assertEqual(modifiers, MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_WIN)

    def test_letters_digits_and_function_keys(self):
        """Windows key codes: capital ASCII for letters and digits, 0x70 for F1."""
        # The virtual-key code of a letter or a digit is its ASCII code.
        self.assertEqual(hotkeys.parse_hotkey("alt+a")[1], ord("A"))
        self.assertEqual(hotkeys.parse_hotkey("alt+7")[1], ord("7"))
        self.assertEqual(hotkeys.parse_hotkey("alt+f1")[1], 0x70)
        self.assertEqual(hotkeys.parse_hotkey("alt+f24")[1], 0x87)

    def test_named_keys(self):
        """The arrow, page and editing keys have fixed codes."""
        for name, code in (("left", 0x25), ("pageup", 0x21), ("space", 0x20), ("tab", 0x09)):
            self.assertEqual(hotkeys.parse_hotkey(f"ctrl+{name}")[1], code, name)

    def test_a_bare_key_is_refused(self):
        """A global shortcut without modifier would take the key from every program."""
        # It would steal the key from every program.
        with self.assertRaisesRegex(ValueError, "modifier"):
            hotkeys.parse_hotkey("a")

    def test_unknown_modifier(self):
        """A typo in a modifier is reported by name."""
        with self.assertRaisesRegex(ValueError, "unknown modifier"):
            hotkeys.parse_hotkey("super+a")

    def test_unknown_key(self):
        """A key that does not exist is reported by name."""
        with self.assertRaisesRegex(ValueError, "unknown key"):
            hotkeys.parse_hotkey("ctrl+banana")

    def test_only_modifiers(self):
        """A shortcut needs a key besides its modifiers."""
        with self.assertRaises(ValueError):
            hotkeys.parse_hotkey("ctrl+alt")

    def test_empty_and_malformed(self):
        """Empty text and stray plus signs are errors, not crashes."""
        for text in ("", "   ", "ctrl+", "+a", "ctrl++a"):
            with self.assertRaises(ValueError, msg=repr(text)):
                hotkeys.parse_hotkey(text)


class NormalizeTest(unittest.TestCase):
    """normalize(): one spelling per shortcut, to detect duplicates."""

    def test_modifiers_come_in_a_fixed_order(self):
        """The canonical form lists the modifiers alphabetically, then the key."""
        self.assertEqual(hotkeys.normalize("Shift+Ctrl+Alt+F5"), "alt+ctrl+shift+f5")

    def test_different_spellings_give_the_same_text(self):
        """Two spellings of one shortcut must compare equal (conflict detection)."""
        self.assertEqual(hotkeys.normalize("control+x"), hotkeys.normalize("CTRL + X"))

    def test_invalid_text_is_still_an_error(self):
        """Normalising does not hide an invalid shortcut."""
        with self.assertRaises(ValueError):
            hotkeys.normalize("x")


if __name__ == "__main__":
    unittest.main()
