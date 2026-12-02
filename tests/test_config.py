"""Tests of the XML configuration: loading, saving, validation, legacy format."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from usb_dashboard import catalog
from usb_dashboard import config
from usb_dashboard.config import Config, ConfigError, Page, WidgetConfig


def single(widgets: list) -> Config:
    """A configuration with one page holding the given widgets."""
    return Config(pages=[Page("Main", widgets)])


def write(directory: str, text: str) -> Path:
    """Write a configuration file in a temporary directory and return its path."""
    path = Path(directory) / "config.xml"
    path.write_text(text, encoding="utf-8")
    return path


class DefaultsTest(unittest.TestCase):
    """The default configuration."""

    def test_default_configuration_is_valid(self):
        """The defaults must pass the same checks as a file."""
        Config().check()  # does not raise

    def test_options_default_from_the_catalog(self):
        """A widget gets the catalog's default for every option it is not given."""
        widget = WidgetConfig("c", "cpu", 0, 0)
        self.assertEqual(widget.options, catalog.default_options("cpu"))


class RoundTripTest(unittest.TestCase):
    """Writing and reading the file."""

    def test_save_then_load_gives_the_same_configuration(self):
        """Saving then loading changes nothing."""
        original = Config()
        original.colors["accent"] = "#112233"
        del original.pages[0].widgets[-3:]  # network, audio and fans: free the bottom of the screen
        original.pages[0].widgets.append(WidgetConfig("clock2", "clock", 0, 210,
                                             {"timezone": "Asia/Tokyo", "show_date": False}))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save(original, path)
            loaded = config.load(path)
        self.assertEqual(loaded, original)

    def test_missing_default_file_gives_defaults(self):
        """Without a configuration file the defaults apply."""
        with tempfile.TemporaryDirectory() as directory:
            # Both files are redirected: a real config.local.xml on the machine
            # running the tests must not leak into them.
            with mock.patch.object(config, "DEFAULT_PATH", Path(directory) / "config.json"), \
                    mock.patch.object(config, "LOCAL_PATH", Path(directory) / "config.local.json"), \
                    mock.patch.object(config, "LEGACY_DEFAULT_PATH", Path(directory) / "config.xml"), \
                    mock.patch.object(config, "LEGACY_LOCAL_PATH", Path(directory) / "config.local.xml"):
                self.assertEqual(config.load(None), Config())

    def test_missing_explicit_file_is_an_error(self):
        """A file named on the command line must exist."""
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ConfigError):
                config.load(Path(directory) / "absent.xml")


class LocalConfigTest(unittest.TestCase):
    """config.local.json: the owner's private configuration, which wins over config.json."""

    def setUp(self):
        """A temporary folder standing in for the project root."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.shared = Path(directory.name) / "config.json"
        self.local = Path(directory.name) / "config.local.json"
        # The previous XML names are redirected too, so that a real XML file of the
        # machine running the tests can never be read.
        legacy = {"LEGACY_DEFAULT_PATH": Path(directory.name) / "config.xml",
                  "LEGACY_LOCAL_PATH": Path(directory.name) / "config.local.xml"}
        for name, path in (("DEFAULT_PATH", self.shared), ("LOCAL_PATH", self.local), *legacy.items()):
            patcher = mock.patch.object(config, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)

    def weather_city(self, loaded):
        """The city of the first weather widget of a loaded configuration."""
        return next(widget.options["city"] for widget in loaded.pages[0].widgets
                    if widget.type == "weather")

    def test_the_shared_file_is_used_without_a_local_one(self):
        """Without config.local.xml the committed config.xml applies."""
        self.assertEqual(config.default_path(), self.shared)

    def test_the_local_file_wins_when_it_exists(self):
        """Private settings override the shared ones, whatever the shared file says."""
        self.local.write_text("{}", encoding="utf-8")
        self.assertEqual(config.default_path(), self.local)

    def test_load_reads_the_local_file(self):
        """load() without a path reads the local file, not the shared one."""
        shared, private = Config(), Config()
        shared.pages[0].widgets[1].options["city"] = "London"
        private.pages[0].widgets[1].options["city"] = "Home Town"
        config.save(shared, self.shared)
        config.save(private, self.local)
        self.assertEqual(self.weather_city(config.load(None)), "Home Town")

    def test_save_writes_the_local_file_when_there_is_one(self):
        """The editor saves into the file that is actually in use."""
        self.local.write_text("{}", encoding="utf-8")
        config.save(Config())
        self.assertIn('"pages"', self.local.read_text(encoding="utf-8"))
        self.assertFalse(self.shared.exists())

    def test_an_explicit_path_always_wins(self):
        """--config names the file to use, local file or not."""
        self.local.write_text("{}", encoding="utf-8")
        other = self.shared.with_name("other.json")
        config.save(Config(), other)
        self.assertEqual(config.load(other), Config())


class ValidationTest(unittest.TestCase):
    """Everything a configuration must satisfy."""

    def load(self, xml: str):
        with tempfile.TemporaryDirectory() as directory:
            return config.load(write(directory, xml))

    def test_invalid_xml(self):
        """Broken XML is reported as a configuration error."""
        with self.assertRaises(ConfigError):
            self.load("<dashboard>")

    def test_unknown_widget_type(self):
        """A kind that does not exist is refused."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><widgets><widget id="a" type="toaster" x="0" y="0"/>'
                      "</widgets></dashboard>")

    def test_unknown_option(self):
        """An option that is not in the catalog is most likely a typo."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><widgets><widget id="a" type="ram" x="0" y="0">'
                      '<option name="color">red</option></widget></widgets></dashboard>')

    def test_unknown_color(self):
        """Only the palette's colour names are allowed."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><colors><color name="pink">#fff</color></colors></dashboard>')

    def test_invalid_color_value(self):
        """A colour that Pillow cannot read is refused."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><colors><color name="bg">notacolor</color></colors></dashboard>')

    def test_overlapping_widgets(self):
        """Two widgets on the same pixels are refused."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><widgets><widget id="a" type="ram" x="0" y="0"/>'
                      '<widget id="b" type="ram" x="10" y="10"/></widgets></dashboard>')

    def test_widget_outside_the_screen(self):
        """A widget that sticks out of the screen is refused."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><widgets><widget id="a" type="ram" x="400" y="0"/>'
                      "</widgets></dashboard>")

    def test_duplicate_ids(self):
        """Two widgets of one page cannot share an id."""
        config_ = single([WidgetConfig("a", "ram", 0, 0), WidgetConfig("a", "ram", 0, 100)])
        with self.assertRaises(ValueError):
            config_.check()

    def test_invalid_id(self):
        """Ids are lowercase words, so that they are safe in messages and XML."""
        with self.assertRaises(ValueError):
            single([WidgetConfig("Bad Id", "ram", 0, 0)]).check()

    def test_unknown_time_zone(self):
        """A clock needs a time zone that exists."""
        with self.assertRaises(ValueError):
            single([WidgetConfig("c", "clock", 0, 0, {"timezone": "Mars/Olympus"})]).check()

    def test_weather_needs_both_coordinates_or_none(self):
        """Half a position is a mistake: both or neither."""
        options = {"latitude": "43", "longitude": ""}
        with self.assertRaises(ValueError):
            single([WidgetConfig("w", "weather", 0, 0, options)]).check()

    def test_weather_coordinates_must_be_numbers_in_range(self):
        """Coordinates are numbers within the valid ranges."""
        for latitude, longitude in (("abc", "1"), ("95", "1"), ("1", "200")):
            options = {"latitude": latitude, "longitude": longitude}
            with self.assertRaises(ValueError, msg=(latitude, longitude)):
                single([WidgetConfig("w", "weather", 0, 0, options)]).check()

    def test_weather_city_cannot_be_empty(self):
        """A weather widget needs a city to show."""
        with self.assertRaises(ValueError):
            single([WidgetConfig("w", "weather", 0, 0, {"city": " "})]).check()

    def test_disk_drive_must_look_like_a_drive(self):
        """The drive must be a letter, with or without a colon."""
        with self.assertRaises(ValueError):
            single([WidgetConfig("d", "disk", 0, 0, {"drive": "home"})]).check()

    def test_boolean_option_must_be_true_or_false(self):
        """Check boxes are stored as the words true and false."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><widgets><widget id="a" type="clock" x="0" y="0">'
                      '<option name="show_date">maybe</option></widget></widgets></dashboard>')


class LegacyFormatTest(unittest.TestCase):
    """Reading the old file format."""

    def test_previous_format_is_converted(self):
        """The old format (city, fields, layout) becomes the default widgets."""
        xml = ('<dashboard><city name="Nice" latitude="43.7" longitude="7.2"/>'
               "<timezone>Asia/Tokyo</timezone>"
               '<fields><field name="gpu" enabled="false"/>'
               '<field name="cpu.threads" enabled="false"/></fields>'
               '<layout><panel name="cpu" x="5" y="52"/></layout></dashboard>')
        with tempfile.TemporaryDirectory() as directory:
            loaded = config.load(write(directory, xml))
        by_id = {widget.id: widget for widget in loaded.pages[0].widgets}
        self.assertNotIn("gpu", by_id)  # a hidden panel is removed
        self.assertEqual(by_id["weather"].options["city"], "Nice")
        self.assertEqual(by_id["clock"].options["timezone"], "Asia/Tokyo")
        self.assertFalse(by_id["cpu"].options["show_threads"])

    def test_unknown_legacy_field(self):
        """An unknown field in the old format is refused as well."""
        xml = '<dashboard><fields><field name="toaster.heat"/></fields></dashboard>'
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ConfigError):
                config.load(write(directory, xml))


class PagesTest(unittest.TestCase):
    """Several pages, and the keyboard shortcuts that switch between them."""

    def load(self, xml: str):
        with tempfile.TemporaryDirectory() as directory:
            return config.load(write(directory, xml))

    PAGES = (
        '<dashboard><pages>'
        '<page name="Main" hotkey="ctrl+alt+1"><widget id="a" type="ram" x="0" y="0"/></page>'
        '<page name="Games"><widget id="a" type="ram" x="0" y="0"/></page>'
        "</pages>%s</dashboard>")

    def test_pages_are_read_with_their_shortcut(self):
        """A page has a name and an optional shortcut."""
        loaded = self.load(self.PAGES % "")
        self.assertEqual([page.name for page in loaded.pages], ["Main", "Games"])
        self.assertEqual(loaded.pages[0].hotkey, "ctrl+alt+1")
        self.assertEqual(loaded.pages[1].hotkey, "")

    def test_widget_ids_only_need_to_be_unique_within_a_page(self):
        """Each page has its own layout, so ids may repeat across pages."""
        # Both pages use the id "a": allowed, since each page has its own layout.
        self.assertEqual(len(self.load(self.PAGES % "").pages), 2)

    def test_round_trip_with_pages_and_shortcuts(self):
        """Saving then loading changes nothing."""
        original = Config(pages=[Page("One", [WidgetConfig("a", "ram", 0, 0)], "ctrl+alt+1"),
                                 Page("Two", [WidgetConfig("b", "network", 5, 5)])],
                          hotkeys={**config.HOTKEY_ACTIONS, "next_page": "ctrl+shift+n",
                                   "previous_page": "", "timer_toggle": "alt+t",
                                   "timer_more_minutes": "ctrl+alt+up"})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save(original, path)
            self.assertEqual(config.load(path), original)

    def test_a_file_with_only_widgets_is_one_page(self):
        """Files from before pages existed keep working."""
        # The format from before pages existed.
        loaded = self.load('<dashboard><widgets><widget id="a" type="ram" x="0" y="0"/>'
                           "</widgets></dashboard>")
        self.assertEqual([page.name for page in loaded.pages], ["Main"])
        self.assertEqual(loaded.pages[0].widgets[0].id, "a")

    def test_default_shortcuts(self):
        """The defaults are ctrl+alt+right and ctrl+alt+left."""
        # The timer shortcuts have no default: a chosen combination could clash.
        self.assertEqual({action: text for action, text in Config().hotkeys.items() if text},
                         {"next_page": "ctrl+alt+right", "previous_page": "ctrl+alt+left"})
        # Every timer action exists, and none has a default.
        timer_actions = [action for action in Config().hotkeys if action.startswith("timer_")]
        self.assertEqual(len(timer_actions), 6)

    def test_shortcuts_are_read_from_the_file(self):
        """The file can change or empty the global shortcuts."""
        loaded = self.load(self.PAGES % '<hotkeys><hotkey action="next_page">alt+n</hotkey>'
                           '<hotkey action="previous_page"></hotkey></hotkeys>')
        self.assertEqual(loaded.hotkeys["next_page"], "alt+n")
        self.assertEqual(loaded.hotkeys["previous_page"], "")
        # The actions that the file does not mention keep their default.
        self.assertEqual(set(loaded.hotkeys), set(config.HOTKEY_ACTIONS))

    # Files are written by the editor and kept by the user for months: adding actions
    # to HOTKEY_ACTIONS must never make an older file fail to load. Only the actions of
    # the file are read; the others keep their default (empty for the timer's).

    def test_a_file_from_before_the_new_timer_shortcuts_still_loads(self):
        """Old files only know four actions: the new ones are empty, nothing is refused."""
        loaded = self.load(self.PAGES % (
            '<hotkeys><hotkey action="next_page">alt+n</hotkey>'
            '<hotkey action="timer_toggle">alt+t</hotkey>'
            '<hotkey action="timer_reset">alt+r</hotkey></hotkeys>'))
        self.assertEqual(loaded.hotkeys["timer_toggle"], "alt+t")
        for action in ("timer_pause", "timer_resume", "timer_more_minutes", "timer_fewer_minutes"):
            self.assertEqual(loaded.hotkeys[action], "")

    def test_the_new_timer_shortcuts_are_read_and_saved(self):
        """Pause, resume and the minutes shortcuts survive a round trip through the file."""
        original = Config(hotkeys={**config.HOTKEY_ACTIONS, "timer_pause": "alt+p",
                                   "timer_resume": "alt+o", "timer_more_minutes": "alt+up",
                                   "timer_fewer_minutes": "alt+down"})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save(original, path)
            self.assertEqual(config.load(path).hotkeys, original.hotkeys)

    def test_two_timer_actions_cannot_share_a_shortcut(self):
        """The check treats the new actions like the others."""
        with self.assertRaisesRegex(ValueError, "used for both"):
            Config(hotkeys={**config.HOTKEY_ACTIONS, "timer_pause": "alt+p",
                            "timer_resume": "Alt+P"}).check()

    def test_every_action_has_a_label_and_exactly_one_group(self):
        """What the editor shows is complete: no action lacks a label, none is shown twice."""
        self.assertEqual(set(config.HOTKEY_LABELS), set(config.HOTKEY_ACTIONS))
        grouped = [action for actions in config.HOTKEY_GROUPS.values() for action in actions]
        self.assertEqual(sorted(grouped), sorted(config.HOTKEY_ACTIONS))

    def test_an_invalid_file_can_be_read_without_validation(self):
        """The editor opens a file that breaks the rules so that it can be fixed."""
        # Two widgets at the same place: readable, but rejected by check().
        overlapping = ('<dashboard><widgets><widget id="a" type="ram" x="0" y="0"/>'
                       '<widget id="b" type="ram" x="0" y="0"/></widgets></dashboard>')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.xml"
            path.write_text(overlapping, encoding="utf-8")
            # Normal loading refuses the file (ConfigError is a SystemExit)...
            with self.assertRaises(SystemExit):
                config.load(path)
            # ...but the editor's way of loading returns what is in it.
            loaded = config.load(path, validate=False)
        self.assertEqual([w.id for w in loaded.pages[0].widgets], ["a", "b"])
        # The problem is still there to be reported when the user tries to save.
        with self.assertRaises(ValueError):
            loaded.check()

    def test_page_names_must_be_unique(self):
        """Pages are chosen by name in the editor, so names cannot repeat."""
        with self.assertRaises(ValueError):
            Config(pages=[Page("A"), Page("A")]).check()

    def test_page_names_cannot_be_empty(self):
        """A page with no name could not be told apart in the list."""
        with self.assertRaises(ValueError):
            Config(pages=[Page("  ")]).check()

    def test_at_least_one_page(self):
        """The dashboard always has something to show."""
        with self.assertRaises(ValueError):
            Config(pages=[]).check()

    def test_an_error_names_its_page_when_there_are_several(self):
        """The user must know which page to fix."""
        bad = Page("Games", [WidgetConfig("Bad Id", "ram", 0, 0)])
        with self.assertRaisesRegex(ValueError, "Games"):
            Config(pages=[Page("Main"), bad]).check()

    def test_an_error_is_not_prefixed_with_a_single_page(self):
        """With one page, naming it would be noise."""
        with self.assertRaises(ValueError) as caught:
            single([WidgetConfig("Bad Id", "ram", 0, 0)]).check()
        self.assertNotIn("page", str(caught.exception))

    def test_invalid_shortcut(self):
        """A shortcut must be valid, with a modifier."""
        with self.assertRaises(ValueError):
            Config(hotkeys={"next_page": "right", "previous_page": ""}).check()

    def test_same_shortcut_twice_even_written_differently(self):
        """Two actions cannot share a shortcut, however it is spelled."""
        config_ = Config(hotkeys={"next_page": "ctrl+alt+x", "previous_page": "Alt + Ctrl + X"})
        with self.assertRaisesRegex(ValueError, "used for both"):
            config_.check()

    def test_page_shortcut_cannot_reuse_a_global_one(self):
        """A page shortcut counts with the global ones when looking for conflicts."""
        config_ = Config(pages=[Page("A", hotkey="ctrl+alt+right")])
        with self.assertRaises(ValueError):
            config_.check()

    def test_unknown_shortcut_action(self):
        """An unknown action is most likely a typo: refuse it."""
        with self.assertRaises(ConfigError):
            self.load('<dashboard><hotkeys><hotkey action="explode">ctrl+x</hotkey>'
                      "</hotkeys></dashboard>")




class OptionKindsTest(unittest.TestCase):
    """The "choice" and "int" option kinds, and the checks of the newer widgets."""

    def check(self, kind, **options):
        """Check a configuration with one widget of a kind, with some options changed."""
        single([WidgetConfig("w", kind, 0, 0, options)]).check()

    def test_every_kind_is_valid_with_its_defaults(self):
        """A widget added from the editor, untouched, must always be acceptable."""
        for kind in catalog.TYPES:
            self.check(kind)

    def test_a_choice_must_be_one_of_the_allowed_values(self):
        """A value outside the list is refused, with the allowed ones in the message."""
        with self.assertRaisesRegex(ValueError, "cpu, gpu"):
            self.check("graph", metric="toaster")

    def test_every_allowed_choice_is_accepted(self):
        """Each value the editor offers passes."""
        for metric in ("cpu", "gpu", "ram", "net_down", "net_up"):
            self.check("graph", metric=metric)

    def test_an_int_must_be_a_whole_number(self):
        """Text that is not a number is refused."""
        for text in ("abc", "", "1.5", "ten"):
            with self.assertRaisesRegex(ValueError, "whole number", msg=text):
                self.check("graph", minutes=text)

    def test_an_int_must_be_in_range(self):
        """The catalog's minimum and maximum are enforced, ends included."""
        self.check("graph", minutes="1")
        self.check("graph", minutes="60")
        for text in ("0", "61", "-5"):
            with self.assertRaisesRegex(ValueError, "between 1 and 60", msg=text):
                self.check("graph", minutes=text)

    def test_an_int_with_spaces_is_accepted(self):
        """Stray spaces, as typed in a spin box, do not matter."""
        self.check("processes", count=" 3 ")

    def test_a_news_feed_must_be_a_web_address(self):
        """A local file as a feed address would let the config read the disk."""
        for url in ("file:///C:/secret.xml", "C:\feed.xml", "ftp://x/y", ""):
            with self.assertRaises(ValueError, msg=url):
                self.check("rss", url=url)
        self.check("rss", url="https://example.test/feed.xml")

    def test_a_forecast_has_the_same_rules_as_the_weather(self):
        """City and coordinates are validated for the forecast too."""
        with self.assertRaises(ValueError):
            self.check("forecast", city=" ")
        with self.assertRaises(ValueError):
            self.check("forecast", latitude="10", longitude="")

    def test_the_new_options_survive_a_round_trip(self):
        """Choices and numbers are saved and read back unchanged."""
        original = single([WidgetConfig("g", "graph", 0, 0, {"metric": "ram", "minutes": "30"}),
                           WidgetConfig("t", "timer", 233, 0, {"mode": "stopwatch", "beep": False})])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save(original, path)
            self.assertEqual(config.load(path), original)

    def test_every_kind_has_a_size_that_fits_the_screen(self):
        """No widget can be bigger than the screen."""
        for kind in catalog.TYPES.values():
            width, height = kind.size
            self.assertTrue(0 < width <= catalog.WIDTH and 0 < height <= catalog.HEIGHT, kind.name)


class JsonFormatTest(unittest.TestCase):
    """The JSON file: what is written, what is read, and what is refused."""

    def write(self, directory, document):
        """A JSON file with the given content, returned as a path."""
        path = Path(directory) / "config.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_saved_file_is_readable_json_with_every_option(self):
        """The file is plain JSON, and documents every option of every widget."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save(Config(), path)
            document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(document["version"], config.FORMAT_VERSION)
        clock = document["pages"][0]["widgets"][0]
        self.assertEqual(clock["type"], "clock")
        self.assertEqual(clock["options"]["show_date"], True)  # a real JSON boolean

    def test_a_partial_file_keeps_the_defaults(self):
        """Whatever is missing keeps its default, as in the XML format."""
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory, {"colors": {"accent": "#112233"}})
            loaded = config.load(path)
        self.assertEqual(loaded.colors["accent"], "#112233")
        self.assertEqual(loaded.pages, Config().pages)

    def test_an_unknown_format_version_is_refused(self):
        """A file of another version is not misread."""
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ConfigError, "unknown format version"):
                config.load(self.write(directory, {"version": 99}))

    def test_invalid_json_is_an_error_naming_the_file(self):
        """A broken file stops with a message that names it."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("{ not json", encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "invalid JSON"):
                config.load(path)

    def test_the_document_must_be_an_object(self):
        """A list at the top level is refused."""
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ConfigError, "JSON object"):
                config.load(self.write(directory, [1, 2]))

    def test_a_boolean_option_must_be_a_json_boolean(self):
        """"true" as text is not a boolean in JSON."""
        page = {"name": "Main", "widgets": [{"id": "clock", "type": "clock", "x": 0, "y": 0,
                                             "options": {"show_date": "true"}}]}
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ConfigError, "expected true or false"):
                config.load(self.write(directory, {"pages": [page]}))

    def test_coordinates_must_be_integers(self):
        """A position given as text is refused."""
        page = {"name": "Main", "widgets": [{"id": "ram", "type": "ram", "x": "5", "y": 0}]}
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ConfigError, "integers"):
                config.load(self.write(directory, {"pages": [page]}))

    def test_unknown_widget_type_and_option_are_refused(self):
        """Typos are reported, as in the XML format."""
        with tempfile.TemporaryDirectory() as directory:
            bad_type = {"pages": [{"name": "A", "widgets": [
                {"id": "x", "type": "toaster", "x": 0, "y": 0}]}]}
            with self.assertRaisesRegex(ConfigError, "unknown type"):
                config.load(self.write(directory, bad_type))
            bad_option = {"pages": [{"name": "A", "widgets": [
                {"id": "x", "type": "ram", "x": 0, "y": 0, "options": {"colour": "red"}}]}]}
            with self.assertRaisesRegex(ConfigError, "unknown option"):
                config.load(self.write(directory, bad_option))

    def test_unknown_colour_and_shortcut_action_are_refused(self):
        """The colours and the shortcut actions are the known ones only."""
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ConfigError, "unknown colour"):
                config.load(self.write(directory, {"colors": {"pink": "#ffffff"}}))
            with self.assertRaisesRegex(ConfigError, "unknown shortcut action"):
                config.load(self.write(directory, {"hotkeys": {"jump": "ctrl+j"}}))

    def test_an_invalid_layout_is_refused_when_validating(self):
        """The same checks as the XML: overlapping widgets are an error."""
        page = {"name": "Main", "widgets": [
            {"id": "a", "type": "ram", "x": 0, "y": 0},
            {"id": "b", "type": "ram", "x": 10, "y": 10}]}
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ConfigError, "overlap"):
                config.load(self.write(directory, {"pages": [page]}))

    def test_the_pages_and_shortcuts_round_trip(self):
        """Pages, their shortcuts and the global ones are kept exactly."""
        original = Config(pages=[Page("Main", config.default_widgets()[:2], "ctrl+alt+1"),
                                 Page("Games", [], "")])
        original.hotkeys["next_page"] = "ctrl+alt+n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            config.save(original, path)
            self.assertEqual(config.load(path), original)


class SingleSourceTest(unittest.TestCase):
    """At run time one file is read: the JSON one wins over the XML of the same level."""

    def setUp(self):
        """Redirect every configuration path into a temporary folder."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.paths = {"DEFAULT_PATH": root / "config.json", "LOCAL_PATH": root / "config.local.json",
                      "LEGACY_DEFAULT_PATH": root / "config.xml",
                      "LEGACY_LOCAL_PATH": root / "config.local.xml"}
        for name, path in self.paths.items():
            patcher = mock.patch.object(config, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_xml_is_used_while_there_is_no_json(self):
        """Before the migration, the previous file is still the one read."""
        self.paths["LEGACY_DEFAULT_PATH"].write_text(
            "<dashboard><colors><color name=\"accent\">#112233</color></colors></dashboard>",
            encoding="utf-8")
        self.assertEqual(config.load(None).colors["accent"], "#112233")

    def test_a_json_file_beside_the_xml_takes_over(self):
        """Once the JSON exists, the XML is ignored, even if it differs."""
        self.paths["LEGACY_DEFAULT_PATH"].write_text("<dashboard/>", encoding="utf-8")
        self.paths["DEFAULT_PATH"].write_text('{"colors": {"accent": "#445566"}}', encoding="utf-8")
        self.assertEqual(config.default_path(), self.paths["DEFAULT_PATH"])
        self.assertEqual(config.load(None).colors["accent"], "#445566")

    def test_the_owners_file_comes_before_the_shared_one(self):
        """The local XML still beats the shared JSON, as the local file always did."""
        self.paths["LEGACY_LOCAL_PATH"].write_text("<dashboard/>", encoding="utf-8")
        self.paths["DEFAULT_PATH"].write_text("{}", encoding="utf-8")
        self.assertEqual(config.default_path(), self.paths["LEGACY_LOCAL_PATH"])

    def test_saving_over_an_xml_file_writes_json_beside_it(self):
        """The XML is never written again: the single format on disk is JSON."""
        xml = self.paths["LEGACY_DEFAULT_PATH"]
        xml.write_text("<dashboard/>", encoding="utf-8")
        config.save(Config(), xml)
        self.assertEqual(xml.read_text(encoding="utf-8"), "<dashboard/>")
        self.assertTrue(self.paths["DEFAULT_PATH"].exists())


class MigrationTest(unittest.TestCase):
    """migrate(): the one-time conversion of an XML file to JSON."""

    XML = ("<dashboard><pages><page name=\"Main\"><widget id=\"ram\" type=\"ram\" x=\"5\" y=\"5\"/>"
           "</page></pages><colors><color name=\"accent\">#112233</color></colors></dashboard>")

    def setUp(self):
        """A folder with an XML file in it."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.source = self.folder / "config.xml"
        self.source.write_text(self.XML, encoding="utf-8")

    def test_the_converted_file_holds_the_same_configuration(self):
        """The JSON file loads to what the XML file said."""
        target = config.migrate(self.source)
        self.assertEqual(target, self.folder / "config.json")
        self.assertEqual(config.load(target, validate=False), config.load(self.source, validate=False))

    def test_the_xml_file_is_kept(self):
        """Nothing is deleted: the XML stays as a backup until removed by hand."""
        config.migrate(self.source)
        self.assertEqual(self.source.read_text(encoding="utf-8"), self.XML)

    def test_an_existing_json_file_is_never_overwritten(self):
        """Converting again must not lose the changes made since."""
        (self.folder / "config.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, "already exists"):
            config.migrate(self.source)
        self.assertEqual((self.folder / "config.json").read_text(encoding="utf-8"), "{}")

    def test_an_invalid_xml_file_is_not_converted(self):
        """A file that does not pass the checks is reported and nothing is written."""
        self.source.write_text(self.XML.replace('x=\"5\" y=\"5\"', 'x=\"500\" y=\"5\"'),
                               encoding="utf-8")
        with self.assertRaises(ConfigError):
            config.migrate(self.source)
        self.assertFalse((self.folder / "config.json").exists())

    def test_without_a_path_the_owners_file_is_converted_first(self):
        """The local XML is the one migrated when no path is given."""
        local = self.folder / "config.local.xml"
        local.write_text(self.XML, encoding="utf-8")
        with mock.patch.object(config, "LEGACY_LOCAL_PATH", local), \
                mock.patch.object(config, "LEGACY_DEFAULT_PATH", self.source):
            self.assertEqual(config.migrate(), self.folder / "config.local.json")

    def test_without_any_xml_there_is_nothing_to_convert(self):
        """No file, no conversion: a clear message."""
        with mock.patch.object(config, "LEGACY_LOCAL_PATH", self.folder / "none.xml"), \
                mock.patch.object(config, "LEGACY_DEFAULT_PATH", self.folder / "none2.xml"):
            with self.assertRaisesRegex(ConfigError, "no previous XML"):
                config.migrate()

    def test_the_command_line_converts_and_reports_the_file(self):
        """`migrate FILE` prints the file it wrote."""
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(config.main(["migrate", str(self.source)]), 0)
        self.assertIn("config.json", printed.getvalue())


if __name__ == "__main__":
    unittest.main()
