"""Tests of the browser's part of the configuration: what is accepted, and what is refused.

The same check accepts the section from the API and from the file, so these tests are
the guarantee that the browser can never save what the dashboard cannot read.
"""

import copy
import unittest

from usb_dashboard import web_settings

FEED = {"name": "BBC", "url": "https://feeds.example/rss"}
PLACE = {"name": "Lyon", "city": "Lyon"}


def section(**changes):
    """A valid browser section, with some parts changed."""
    value = {
        "feeds": [copy.deepcopy(FEED)],
        "places": [copy.deepcopy(PLACE)],
        "displays": [
            {"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar"},
            {"id": "c_drive", "kind": "metric", "source": "disk", "style": "disk",
             "options": {"drive": "c"}},
            {"id": "news", "kind": "feed", "options": {"feed": "BBC", "count": 5}},
            {"id": "lyon", "kind": "weather", "options": {"place": "Lyon"}},
            {"id": "lyon_days", "kind": "forecast", "options": {"place": "Lyon", "mode": "daily"}},
        ],
        "layouts": {
            "desktop": [{"id": "cpu_bar", "x": 0, "y": 0, "w": 4, "h": 3}],
            "tablet": [{"id": "cpu_bar", "x": 0, "y": 0, "w": 4, "h": 3}],
        },
    }
    value.update(changes)
    return value


class AcceptanceTest(unittest.TestCase):
    """A valid section is accepted and normalised."""

    def test_a_valid_section_is_accepted(self):
        """Every kind of display, feeds, places and layouts."""
        checked = web_settings.check(section())
        self.assertEqual(len(checked["displays"]), 5)

    def test_the_drive_letter_is_normalised(self):
        """"c" becomes "C:", as the USB screen writes it."""
        checked = web_settings.check(section())
        disk = next(item for item in checked["displays"] if item["id"] == "c_drive")
        self.assertEqual(disk["options"]["drive"], "C:")

    def test_an_empty_section_is_fine(self):
        """Nothing configured yet is a valid state."""
        self.assertEqual(web_settings.check({}), web_settings.default())

    def test_the_default_section_round_trips(self):
        """Checking the checked section changes nothing."""
        checked = web_settings.check(section())
        self.assertEqual(web_settings.check(checked), checked)


class RefusalTest(unittest.TestCase):
    """Each rule is enforced, with a message that names the problem."""

    def refused(self, value, message):
        """The section is refused, and the message says why."""
        with self.assertRaisesRegex(ValueError, message):
            web_settings.check(value)

    def test_the_section_is_an_object(self):
        """A list is not a section."""
        self.refused([], "must be an object")

    def test_an_unknown_part_is_refused(self):
        """A typo in a part name would silently do nothing."""
        self.refused(section(colours={}), "unknown part")

    def test_a_feed_address_must_be_web(self):
        """Only http and https: a local file is never a feed."""
        self.refused(section(feeds=[{"name": "X", "url": "file:///etc/passwd"}]), "http")

    def test_feed_and_place_names_are_unique(self):
        """Two feeds with the same name cannot be told apart."""
        self.refused(section(feeds=[FEED, dict(FEED)]), "called")

    def test_a_place_needs_a_city_or_coordinates(self):
        """Half a position is not a place."""
        self.refused(section(places=[{"name": "X", "latitude": 45.0}]), "needs a city")

    def test_coordinates_must_be_on_the_earth(self):
        """A latitude of 120 is refused."""
        self.refused(section(places=[{"name": "X", "latitude": 120, "longitude": 0}]), "out of range")

    def test_a_metric_source_must_exist(self):
        """Unknown sources are refused, with the list of the valid ones."""
        self.refused(section(displays=[{"id": "x", "kind": "metric", "source": "fan", "style": "bar"}]),
                     "unknown source")

    def test_a_style_must_suit_its_source(self):
        """A drive cannot be a graph of the processor."""
        self.refused(section(displays=[{"id": "x", "kind": "metric", "source": "disk", "style": "graph"}]),
                     "cannot be shown")

    def test_a_display_identifier_is_lowercase_and_unique(self):
        """Identifiers end up in URLs and in the layouts."""
        self.refused(section(displays=[{"id": "Bad Name", "kind": "metric", "source": "cpu", "style": "bar"}]),
                     "invalid display identifier")
        duplicated = [{"id": "a", "kind": "metric", "source": "cpu", "style": "bar"}] * 2
        self.refused(section(displays=duplicated), "two displays")

    def test_a_feed_display_names_an_existing_feed(self):
        """A display cannot show a feed that is not configured."""
        self.refused(section(displays=[{"id": "n", "kind": "feed", "options": {"feed": "Nope"}}]),
                     "no feed called")

    def test_a_weather_display_names_an_existing_place(self):
        """A weather display needs a place."""
        self.refused(section(displays=[{"id": "w", "kind": "weather", "options": {"place": "Nowhere"}}]),
                     "no place called")

    def test_the_headline_count_is_within_the_screen_range(self):
        """Between one and ten headlines."""
        self.refused(section(displays=[{"id": "n", "kind": "feed", "options": {"feed": "BBC", "count": 11}}]),
                     "between 1 and 10")

    def test_the_forecast_mode_is_hours_or_days(self):
        """Nothing else is forecast."""
        self.refused(section(displays=[{"id": "f", "kind": "forecast", "options": {"place": "Lyon", "mode": "monthly"}}]),
                     "hourly or daily")

    def test_a_layout_names_a_known_display(self):
        """A position for a display that does not exist is refused."""
        self.refused(section(layouts={"desktop": [{"id": "ghost", "x": 0, "y": 0, "w": 1, "h": 1}]}),
                     "no display called")

    def test_only_the_desktop_and_tablet_layouts_are_stored(self):
        """The phone layout is never saved: it is derived from the order of the displays."""
        self.refused(section(layouts={"phone": []}), "unknown layout")

    def test_a_position_must_fit_its_grid(self):
        """The desktop has twelve columns, the tablet eight."""
        self.refused(section(layouts={"tablet": [{"id": "cpu_bar", "x": 6, "y": 0, "w": 4, "h": 3}]}),
                     "8-column grid")

    def test_positions_are_whole_numbers(self):
        """A fractional position is refused."""
        self.refused(section(layouts={"desktop": [{"id": "cpu_bar", "x": 0.5, "y": 0, "w": 4, "h": 3}]}),
                     "whole number")


class RefreshAndGaugeTest(unittest.TestCase):
    """The refresh interval of the browser, and the gauge style of the percentages."""

    def refused(self, value, message):
        """The section with this refresh value is refused, with the message."""
        with self.assertRaisesRegex(ValueError, message):
            web_settings.check(section(refresh_seconds=value))

    def test_the_default_refresh_is_two_seconds(self):
        """Without a value, the browser asks for the figures every two seconds."""
        self.assertEqual(web_settings.check(section())["refresh_seconds"], 2)
        self.assertEqual(web_settings.default()["refresh_seconds"], 2)

    def test_a_refresh_within_the_range_is_kept(self):
        """Both ends of the range are valid."""
        for seconds in (1, 30, 60):
            with self.subTest(seconds=seconds):
                checked = web_settings.check(section(refresh_seconds=seconds))
                self.assertEqual(checked["refresh_seconds"], seconds)

    def test_a_refresh_below_one_second_is_refused(self):
        """Faster than a second only loads the computer being measured."""
        self.refused(0, "between 1 and 60")

    def test_a_refresh_above_a_minute_is_refused(self):
        """A minute is the slowest the figures are still useful."""
        self.refused(61, "between 1 and 60")

    def test_a_refresh_must_be_a_whole_number(self):
        """Text, fractions and booleans are not a number of seconds."""
        for value in ("2", 1.5, True):
            with self.subTest(value=value):
                self.refused(value, "whole number of seconds")

    def test_gauge_is_a_style_of_the_percentages(self):
        """The processor, the graphics card and the memory can be shown as gauges."""
        for source in ("cpu", "gpu", "ram"):
            with self.subTest(source=source):
                checked = web_settings.check(section(displays=[
                    {"id": "g", "kind": "metric", "source": source, "style": "gauge"}],
                    layouts={}))
                self.assertEqual(checked["displays"][0]["style"], "gauge")

    def test_gauge_is_refused_for_other_sources(self):
        """A drive or a rate is not a percentage: no gauge for it."""
        with self.assertRaisesRegex(ValueError, "cannot be shown"):
            web_settings.check(section(displays=[
                {"id": "g", "kind": "metric", "source": "network", "style": "gauge"}]))


def display(**changes):
    """A display of the section, with its options (given in `options`) and the other fields."""
    value = {"id": "d", "kind": "processor"}
    value.update(changes)
    return value


class MachineKindsTest(unittest.TestCase):
    """The processor, graphics, audio and process kinds: what they accept, and their defaults."""

    def checked(self, item):
        """The one display of a section holding this item, once checked."""
        return web_settings.check(section(displays=[item], layouts={}))["displays"][0]

    def refused(self, item, message):
        """The section holding this item is refused, and the message says why."""
        with self.assertRaisesRegex(ValueError, message):
            web_settings.check(section(displays=[item], layouts={}))

    def test_processor_options_default_to_true(self):
        """With no options, the processor shows its usage, frequency, temperature and threads."""
        self.assertEqual(self.checked(display(kind="processor"))["options"],
                         {"show_usage": True, "show_frequency": True, "show_temperature": True,
                          "show_threads": True, "usage_style": "bar"})

    def test_graphics_options_default_to_true(self):
        """With no options, the graphics card shows its usage and all four figures."""
        self.assertEqual(self.checked(display(kind="graphics"))["options"],
                         {"show_usage": True, "show_frequency": True, "show_temperature": True,
                          "show_fan": True, "show_fps": True, "usage_style": "bar"})

    def test_memory_options_default_to_true(self):
        """With no options, the memory shows its percentage and its used / total."""
        self.assertEqual(self.checked(display(kind="memory"))["options"],
                         {"show_usage": True, "show_used": True, "show_speed": True,
                          "usage_style": "bar"})

    def test_memory_speed_can_be_turned_off(self):
        """The RAM speed is a switch of its own, and it must be a real boolean."""
        self.assertFalse(self.checked(display(kind="memory", options={"show_speed": False}))
                         ["options"]["show_speed"])
        self.refused(display(kind="memory", options={"show_speed": "no"}),
                     "show_speed must be true or false")

    def test_network_options_default_to_true(self):
        """With no options, the network shows its rates and its local address."""
        self.assertEqual(self.checked(display(kind="network"))["options"],
                         {"show_rates": True, "show_address": True})

    def test_network_switches_can_be_turned_off(self):
        """Each switch of the network can be off, and the other one stays as given."""
        self.assertEqual(self.checked(display(kind="network", options={"show_address": False}))["options"],
                         {"show_rates": True, "show_address": False})

    def test_network_switches_must_be_real_booleans(self):
        """Text, numbers and 0 or 1 are not true or false for the network."""
        for value in ("yes", 1, 0, None):
            with self.subTest(value=value):
                self.refused(display(kind="network", options={"show_rates": value}),
                             "show_rates must be true or false")
                self.refused(display(kind="network", options={"show_address": value}),
                             "show_address must be true or false")

    def test_network_refuses_unknown_options(self):
        """The network has no option of its own beyond its two switches."""
        self.refused(display(kind="network", options={"show_down": True}), "unknown option 'show_down'")

    def test_network_is_not_a_usage_kind(self):
        """The network has no usage, so it gets no usage_style."""
        self.assertNotIn("usage_style", self.checked(display(kind="network"))["options"])

    def test_drive_options_default_to_c_and_true(self):
        """With no options, the drive is C: and shows its usage and its read and write rates."""
        self.assertEqual(self.checked(display(kind="drive"))["options"],
                         {"drive": "C:", "show_usage": True, "show_io": True, "usage_style": "bar"})

    def test_drive_letter_is_normalised_and_switches_kept(self):
        """The letter is written as the USB screen writes it; a switch given is kept."""
        checked = self.checked(display(kind="drive", options={"drive": "d:\\", "show_io": False}))
        self.assertEqual(checked["options"],
                         {"drive": "D:", "show_usage": True, "show_io": False, "usage_style": "bar"})

    def test_usage_style_defaults_to_bar_on_each_usage_kind(self):
        """The usage of the processor, graphics, memory and drive is a bar unless told otherwise."""
        for kind in ("processor", "graphics", "memory", "drive"):
            with self.subTest(kind=kind):
                self.assertEqual(self.checked(display(kind=kind))["options"]["usage_style"], "bar")

    def test_each_usage_style_is_accepted_and_stored(self):
        """Bar, percentage, half gauge and graph are the four styles, on each kind that shows usage."""
        for kind in ("processor", "graphics", "memory", "drive"):
            for style in ("bar", "percent", "gauge", "graph"):
                with self.subTest(kind=kind, style=style):
                    checked = self.checked(display(kind=kind, options={"usage_style": style}))
                    self.assertEqual(checked["options"]["usage_style"], style)

    def test_a_bad_usage_style_is_refused(self):
        """Any other text is refused, and the message names the four styles."""
        for kind in ("processor", "graphics", "memory", "drive"):
            with self.subTest(kind=kind):
                self.refused(display(kind=kind, options={"usage_style": "pie"}),
                             "usage_style must be one of bar, percent, gauge, graph")

    def test_a_usage_style_that_is_not_text_is_refused(self):
        """A number, a null or a list is not a style, even if it looks like one."""
        for style in (1, None, ["bar"], True):
            with self.subTest(style=style):
                self.refused(display(kind="memory", options={"usage_style": style}),
                             "usage_style must be one of")

    def test_the_usage_style_does_not_change_the_other_options(self):
        """The switches given are kept beside the style, and the others get their defaults."""
        checked = self.checked(display(kind="processor",
                                       options={"usage_style": "gauge", "show_threads": False}))
        self.assertEqual(checked["options"],
                         {"show_usage": True, "show_frequency": True, "show_temperature": True,
                          "show_threads": False, "usage_style": "gauge"})

    def test_audio_has_no_usage_style(self):
        """The audio has no usage, so it does not gain a style and refuses one."""
        self.assertNotIn("usage_style", self.checked(display(kind="audio"))["options"])
        self.refused(display(kind="audio", options={"usage_style": "bar"}), "unknown option")

    def test_a_bad_drive_is_refused(self):
        """Not a letter, a path, or a non-text value: refused and named."""
        for drive in ("CC:", "1:", "C:\\Windows", "", 3, None, ["C:"]):
            with self.subTest(drive=drive):
                self.refused(display(kind="drive", options={"drive": drive}), "invalid drive")

    def test_drive_switches_must_be_real_booleans(self):
        """The switches of the drive kind follow the same rule as the others."""
        self.refused(display(kind="drive", options={"show_usage": "yes"}),
                     "show_usage must be true or false")
        self.refused(display(kind="drive", options={"show_io": 1}),
                     "show_io must be true or false")

    def test_memory_switches_must_be_real_booleans(self):
        """Text, numbers and 0 or 1 are not true or false for the memory."""
        for value in ("yes", 1, 0, None):
            with self.subTest(value=value):
                self.refused(display(kind="memory", options={"show_used": value}),
                             "show_used must be true or false")

    def test_memory_and_drive_refuse_unknown_options(self):
        """A misspelt option is refused for the new kinds too."""
        self.refused(display(kind="memory", options={"show_total": True}), "unknown option 'show_total'")
        self.refused(display(kind="drive", options={"letter": "C:"}), "unknown option 'letter'")

    def test_usage_switch_is_refused_as_a_non_boolean(self):
        """The new show_usage switch of the processor and graphics is checked as the others are."""
        self.refused(display(kind="processor", options={"show_usage": "no"}),
                     "show_usage must be true or false")
        self.refused(display(kind="graphics", options={"show_usage": 0}),
                     "show_usage must be true or false")

    def test_audio_options_default_to_true(self):
        """With no options, both the output and the input are shown."""
        self.assertEqual(self.checked(display(kind="audio"))["options"],
                         {"show_output": True, "show_input": True})

    def test_a_switch_can_be_turned_off_and_the_others_are_filled_in(self):
        """A missing option gets its default; the one given is kept as it is."""
        checked = self.checked(display(kind="processor", options={"show_threads": False}))
        self.assertEqual(checked["options"],
                         {"show_usage": True, "show_frequency": True, "show_temperature": True,
                          "show_threads": False, "usage_style": "bar"})

    def test_the_stored_options_are_complete_after_a_round_trip(self):
        """Checking the checked section changes nothing: every option is stored."""
        checked = web_settings.check(section(displays=[display(kind="graphics", options={"show_fan": False})],
                                             layouts={}))
        self.assertEqual(web_settings.check(checked), checked)

    def test_a_switch_must_be_a_real_boolean(self):
        """Text, numbers and 0 or 1 are not true or false."""
        for value in ("yes", 1, 0, None):
            with self.subTest(value=value):
                self.refused(display(kind="audio", options={"show_output": value}),
                             "show_output must be true or false")

    def test_an_unknown_option_is_refused(self):
        """A misspelt option name would silently do nothing: it is refused and named."""
        self.refused(display(kind="graphics", options={"show_fps_counter": True}),
                     "unknown option 'show_fps_counter'")
        self.refused(display(kind="processor", options={"show_fan": True}), "unknown option")
        self.refused(display(kind="audio", options={"sort_by": "cpu"}), "unknown option")

    def test_the_process_ranking_defaults_to_cpu_and_five_rows(self):
        """With no options, the top five programs by CPU."""
        self.assertEqual(self.checked(display(kind="processes"))["options"],
                         {"sort_by": "cpu", "count": 5})

    def test_the_process_ranking_can_sort_by_memory(self):
        """The other ranking the collector computes is memory."""
        self.assertEqual(self.checked(display(kind="processes", options={"sort_by": "memory", "count": 3}))["options"],
                         {"sort_by": "memory", "count": 3})

    def test_an_unknown_sort_key_is_refused(self):
        """Only cpu and memory are rankings the collector computes."""
        self.refused(display(kind="processes", options={"sort_by": "disk"}),
                     "sort_by must be cpu or memory")

    def test_the_process_count_is_between_one_and_ten(self):
        """Both ends are valid; eleven and zero are not."""
        for count in (1, 10):
            with self.subTest(count=count):
                self.assertEqual(self.checked(display(kind="processes", options={"count": count}))["options"]["count"],
                                 count)
        for count in (0, 11):
            with self.subTest(count=count):
                self.refused(display(kind="processes", options={"count": count}), "between 1 and 10")

    def test_the_process_count_must_be_a_whole_number_and_not_a_boolean(self):
        """A boolean is an integer in Python, but true is not a number of rows."""
        for count in (True, "3", 2.5):
            with self.subTest(count=count):
                self.refused(display(kind="processes", options={"count": count}), "whole number")

    def test_the_process_ranking_refuses_unknown_options(self):
        """Only sort_by and count exist for the process ranking."""
        self.refused(display(kind="processes", options={"colour": "red"}), "unknown option 'colour'")

    def test_the_error_lists_the_new_kinds(self):
        """An unknown kind is refused with every kind that is valid."""
        self.refused(display(kind="battery"),
                     "processor, graphics, memory, drive, network, audio, processes, metric, feed, weather, forecast")

    def test_the_existing_kinds_are_unchanged(self):
        """The new kinds do not change how the old ones are checked."""
        checked = web_settings.check(section())
        news = next(item for item in checked["displays"] if item["id"] == "news")
        self.assertEqual(news["options"], {"feed": "BBC", "count": 5})


class PagesTest(unittest.TestCase):
    """The dashboard's pages (swiped left and right) and the page each display sits on."""

    def refused(self, value, message):
        """The section is refused, and the message says why."""
        with self.assertRaisesRegex(ValueError, message):
            web_settings.check(value)

    def test_the_default_is_one_page(self):
        """Without a value, the dashboard has one page, and every display is on page 0."""
        self.assertEqual(web_settings.default()["pages"], 1)
        checked = web_settings.check(section())
        self.assertEqual(checked["pages"], 1)
        for item in checked["displays"]:
            with self.subTest(display=item["id"]):
                self.assertEqual(item["page"], 0)

    def test_each_page_count_from_one_to_five_is_accepted(self):
        """Both ends of the range are valid, and the count is kept as given."""
        for pages in (1, 2, 3, 4, 5):
            with self.subTest(pages=pages):
                self.assertEqual(web_settings.check(section(pages=pages))["pages"], pages)

    def test_a_page_count_outside_one_to_five_is_refused(self):
        """Zero, six and text are not a number of pages; so are booleans and fractions."""
        for pages in (0, 6, True, "2", 1.5, None):
            with self.subTest(pages=pages):
                self.refused(section(pages=pages), "web.pages")

    def test_a_display_can_sit_on_a_later_page(self):
        """A display on page 2 of three is kept with its page number."""
        checked = web_settings.check(section(pages=3, displays=[
            {"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar", "page": 2}]))
        self.assertEqual(checked["displays"][0]["page"], 2)

    def test_a_display_beyond_the_page_count_is_refused(self):
        """Page 2 does not exist in a dashboard of two pages; the message names the display."""
        self.refused(section(pages=2, displays=[
            {"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar", "page": 2}]),
            "display 'cpu_bar'.*does not exist")

    def test_lowering_the_pages_refuses_a_display_on_a_removed_page(self):
        """The user must move the display first: the same section is fine with three pages only."""
        displays = [{"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar", "page": 2}]
        self.assertEqual(web_settings.check(section(pages=3, displays=displays))["pages"], 3)
        self.refused(section(pages=2, displays=displays), "does not exist")

    def test_a_negative_page_is_refused(self):
        """Pages count from zero, so -1 is not a page of the dashboard."""
        self.refused(section(pages=2, displays=[
            {"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar", "page": -1}]),
            "display 'cpu_bar'.*does not exist")

    def test_a_page_that_is_not_a_whole_number_is_refused(self):
        """Text, fractions, booleans and null are not a page number."""
        for page in ("1", 1.0, True, None):
            with self.subTest(page=page):
                self.refused(section(pages=3, displays=[
                    {"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar", "page": page}]),
                    "display 'cpu_bar': page must be a whole number")

    def test_an_old_document_without_the_new_keys_still_loads(self):
        """A file saved before pages existed has neither key: one page, and every display on page 0."""
        old = {"feeds": [], "places": [],
               "displays": [{"id": "cpu_bar", "kind": "metric", "source": "cpu", "style": "bar"}],
               "layouts": {"desktop": [{"id": "cpu_bar", "x": 0, "y": 0, "w": 4, "h": 3}]},
               "refresh_seconds": 2}
        checked = web_settings.check(old)
        self.assertEqual(checked["pages"], 1)
        self.assertEqual(checked["displays"][0]["page"], 0)

    def test_pages_is_an_allowed_part_of_the_section(self):
        """The new key is known, so it is not refused as an unknown part."""
        self.assertEqual(web_settings.check({"pages": 2})["pages"], 2)


if __name__ == "__main__":
    unittest.main()



class UsbScreenSwitchTest(unittest.TestCase):
    """The USB screen editor is hidden by default; the owner turns it on in Settings."""

    def test_hidden_by_default_and_kept_when_turned_on(self):
        self.assertFalse(web_settings.default()["usb_screen"])
        self.assertFalse(web_settings.check({})["usb_screen"])
        self.assertTrue(web_settings.check({"usb_screen": True})["usb_screen"])

    def test_a_value_that_is_not_true_or_false_is_refused(self):
        for value in ("yes", 1, None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "web.usb_screen must be true or false"):
                    web_settings.check({"usb_screen": value})
