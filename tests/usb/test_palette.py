"""Tests of palette.py: changing the colours while the program runs (apply)."""

import sys
import types
import unittest

from usb_dashboard import palette

# The palette's names and their configuration keys, as apply() expects them.
NAMES = {"bg": "BG", "card": "CARD", "line": "LINE", "text": "TEXT", "muted": "MUTED",
         "accent": "ACCENT", "cyan": "CYAN", "success": "SUCCESS", "warning": "WARNING",
         "error": "ERROR"}


def palette_values():
    """The palette's current colours, by configuration key."""
    return {key: getattr(palette, name) for key, name in NAMES.items()}


class PaletteTest(unittest.TestCase):
    """apply(): the constants change, and the modules that imported them see the change."""

    def setUp(self):
        """Remember the palette as it is, and restore it after each test."""
        self.original = palette_values()
        self.addCleanup(palette.apply, self.original)

    def new_palette(self, **changes):
        """The current palette with some colours replaced (by configuration key)."""
        colors = palette_values()
        colors.update(changes)
        return colors

    def fake_module(self, name, **attributes):
        """A module as if it were loaded: registered in sys.modules, removed after the test."""
        module = types.ModuleType(name)
        for attribute, value in attributes.items():
            setattr(module, attribute, value)
        sys.modules[name] = module
        self.addCleanup(sys.modules.pop, name, None)
        return module

    def test_apply_changes_the_constants(self):
        """After apply, the palette module holds the new colours."""
        palette.apply(self.new_palette(accent="#123456"))
        self.assertEqual(palette.ACCENT, "#123456")
        self.assertEqual(palette.TEXT, self.original["text"])

    def test_a_module_that_imported_the_colour_gets_the_new_one(self):
        """A module with `from usb_dashboard.palette import ACCENT` is rebound to the new value."""
        old = self.original["accent"]
        widget = self.fake_module("usb_dashboard.fake_widget", ACCENT=old, LABEL="x")
        palette.apply(self.new_palette(accent="#abcdef"))
        self.assertEqual(widget.ACCENT, "#abcdef")
        self.assertEqual(widget.LABEL, "x")

    def test_a_module_holding_another_value_is_left_alone(self):
        """Only the globals that hold the OLD value of a colour are rebound."""
        other = self.fake_module("usb_dashboard.fake_other", SOMETHING="#777777",
                                 TEXT_COLOUR=self.original["text"])
        palette.apply(self.new_palette(accent="#abcdef"))
        self.assertEqual(other.SOMETHING, "#777777")
        self.assertEqual(other.TEXT_COLOUR, self.original["text"])

    def test_a_module_outside_the_project_is_not_touched(self):
        """Modules of other packages are never rebound, even if they hold the same text."""
        outside = self.fake_module("some_other_package", COLOUR=self.original["accent"])
        palette.apply(self.new_palette(accent="#abcdef"))
        self.assertEqual(outside.COLOUR, self.original["accent"])

    def test_an_unchanged_palette_touches_nothing(self):
        """When no colour differs, no module is rebound at all."""
        widget = self.fake_module("usb_dashboard.fake_same", ACCENT=self.original["accent"])
        palette.apply(self.new_palette())
        self.assertEqual(widget.ACCENT, self.original["accent"])

    def test_each_colour_name_is_updated_independently(self):
        """Changing several colours at once updates each of them, not only the first."""
        widget = self.fake_module("usb_dashboard.fake_many", BG=self.original["bg"],
                                  ERROR=self.original["error"])
        palette.apply(self.new_palette(bg="#000001", error="#000002"))
        self.assertEqual((palette.BG, palette.ERROR), ("#000001", "#000002"))
        self.assertEqual(widget.BG, "#000001")
        self.assertEqual(widget.ERROR, "#000002")

    def test_the_palette_module_is_not_rebound_twice(self):
        """The module's own constants keep the values apply() set (not the old ones)."""
        palette.apply(self.new_palette(card="#0c0c0c"))
        self.assertEqual(palette.CARD, "#0c0c0c")


if __name__ == "__main__":
    unittest.main()
