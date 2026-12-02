"""Tests of usb_catalog.describe(): the browser editor's description of the screen.

The description must agree with the modules it is built from (catalog, layout and
config), so most checks compare it with them directly rather than with copied values.
"""

import json
import re
import unittest

from usb_dashboard import catalog
from usb_dashboard import config
from usb_dashboard.utils import hotkeys
from usb_dashboard.utils import layout
from usb_dashboard import usb_catalog


class DescribeTest(unittest.TestCase):
    """The structure of the dictionary that describe() returns."""

    def setUp(self):
        """Build the description once for each test."""
        self.described = usb_catalog.describe()

    def test_is_json_serialisable(self):
        """The API sends it as it is, so it must hold only JSON values."""
        self.assertEqual(json.loads(json.dumps(self.described)), self.described)

    def test_has_the_documented_keys(self):
        """The keys are the ones the browser editor reads."""
        self.assertEqual(set(self.described),
                         {"screen", "id_pattern", "widgets", "palette", "hotkeys",
                          "keys", "modifiers", "default_pages"})

    def test_screen_comes_from_layout(self):
        """The screen size is the one of the layout module, which the daemon also uses."""
        self.assertEqual(self.described["screen"],
                         {"width": layout.WIDTH, "height": layout.HEIGHT})
        self.assertEqual((layout.WIDTH, layout.HEIGHT), (480, 320))


class WidgetsTest(unittest.TestCase):
    """The widget kinds and their options."""

    def setUp(self):
        """Index the described widgets by name."""
        self.widgets = {w["name"]: w for w in usb_catalog.describe()["widgets"]}

    def test_every_kind_is_described_in_catalog_order(self):
        """No kind is missing, and the order is the catalog's."""
        self.assertEqual([w["name"] for w in usb_catalog.describe()["widgets"]],
                         list(catalog.TYPES))

    def test_size_and_label_match_the_catalog(self):
        """A kind's size and label are the catalog's, not copies."""
        for name, kind in catalog.TYPES.items():
            self.assertEqual(self.widgets[name]["label"], kind.label)
            self.assertEqual((self.widgets[name]["width"], self.widgets[name]["height"]),
                             kind.size)

    def test_options_match_the_catalog(self):
        """Each option keeps its name, label, kind and default, in order."""
        for name, kind in catalog.TYPES.items():
            described = self.widgets[name]["options"]
            self.assertEqual([o["name"] for o in described], [o.name for o in kind.options])
            for entry, option in zip(described, kind.options):
                self.assertEqual(entry["label"], option.label)
                self.assertEqual(entry["kind"], option.kind)
                self.assertEqual(entry["default"], option.default)

    def test_every_option_has_all_its_keys(self):
        """Every option carries the same keys, so the browser needs no missing-key tests."""
        for widget in self.widgets.values():
            for option in widget["options"]:
                self.assertEqual(set(option),
                                 {"name", "label", "kind", "default", "choices",
                                  "minimum", "maximum"})

    def test_choices_and_ranges_are_reported(self):
        """A choice lists its values, an int its range, and other options have none."""
        graph_metric = next(o for o in self.widgets["graph"]["options"] if o["name"] == "metric")
        self.assertEqual(graph_metric["kind"], "choice")
        self.assertEqual(graph_metric["choices"], ["cpu", "gpu", "ram", "net_down", "net_up"])
        minutes = next(o for o in self.widgets["graph"]["options"] if o["name"] == "minutes")
        self.assertEqual((minutes["kind"], minutes["minimum"], minutes["maximum"]),
                         ("int", 1, 60))
        clock_zone = self.widgets["clock"]["options"][0]
        self.assertEqual((clock_zone["choices"], clock_zone["minimum"], clock_zone["maximum"]),
                         ([], 0, 0))

    def test_boolean_default_is_a_real_boolean(self):
        """A check box's default is true or false, not the text of it."""
        show_date = next(o for o in self.widgets["clock"]["options"] if o["name"] == "show_date")
        self.assertIs(show_date["default"], True)


class PaletteAndShortcutsTest(unittest.TestCase):
    """The colour names and the shortcut actions."""

    def test_palette_is_the_default_colours(self):
        """The palette is the list of colours of config.py, with their defaults."""
        self.assertEqual({p["name"]: p["default"] for p in usb_catalog.describe()["palette"]},
                         config.DEFAULT_COLORS)

    def test_every_hotkey_action_has_a_label_and_a_group(self):
        """Each action is shown in the Shortcuts tab, under one group, with its default."""
        hotkeys = usb_catalog.describe()["hotkeys"]
        self.assertEqual({h["action"] for h in hotkeys}, set(config.HOTKEY_ACTIONS))
        for entry in hotkeys:
            self.assertTrue(entry["label"], entry["action"])
            self.assertIn(entry["group"], config.HOTKEY_GROUPS, entry["action"])
            self.assertEqual(entry["default"], config.HOTKEY_ACTIONS[entry["action"]])

    def test_every_palette_colour_has_a_label(self):
        """The Colours section shows one labelled row per colour of config.py."""
        palette = usb_catalog.describe()["palette"]
        self.assertEqual({p["name"] for p in palette}, set(config.DEFAULT_COLORS))
        for entry in palette:
            self.assertTrue(entry["label"], entry["name"])

    def test_keys_and_modifiers_are_the_ones_hotkeys_accepts(self):
        """The browser checks shortcuts with the same names as hotkeys.py parses them."""
        described = usb_catalog.describe()
        self.assertEqual(described["keys"], sorted(hotkeys.KEYS))
        self.assertEqual(described["modifiers"], sorted(hotkeys.MODIFIERS))
        self.assertIn("control", described["modifiers"])
        self.assertIn("f24", described["keys"])

    def test_default_pages_are_the_pages_of_a_new_configuration(self):
        """Use defaults puts back the pages config.py starts with, in the file's format."""
        self.assertEqual(usb_catalog.describe()["default_pages"],
                         config.to_document(config.Config())["pages"])
        names = [page["name"] for page in usb_catalog.describe()["default_pages"]]
        self.assertEqual(names, ["Main"])

    def test_group_is_the_one_that_lists_the_action(self):
        """The next page action is in the Pages group, not in Timer."""
        by_action = {h["action"]: h for h in usb_catalog.describe()["hotkeys"]}
        self.assertEqual(by_action["next_page"]["group"], "Pages")
        self.assertEqual(by_action["timer_toggle"]["group"], "Timer")


class IdPatternTest(unittest.TestCase):
    """The pattern the browser checks widget identifiers with."""

    def test_pattern_is_the_one_of_config(self):
        """The pattern is the one config.py enforces, as text."""
        self.assertEqual(usb_catalog.describe()["id_pattern"], config.ID_PATTERN.pattern)

    def test_pattern_accepts_and_refuses_like_config(self):
        """A name such as clock2 is valid, a name starting with a digit is not."""
        pattern = re.compile(usb_catalog.describe()["id_pattern"])
        self.assertIsNotNone(pattern.match("clock2"))
        self.assertIsNone(pattern.match("2clock"))
        self.assertIsNone(pattern.match("Clock"))
        self.assertIsNone(pattern.match("clock-2"))


if __name__ == "__main__":
    unittest.main()
