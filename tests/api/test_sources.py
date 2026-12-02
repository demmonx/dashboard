"""Tests of the internet sources: the caches, the answers they keep and the refusals.

The downloads are fakes that count their calls, and the clock is moved by hand, so the
cache windows are checked exactly.
"""

import unittest

from usb_dashboard.api import sources
from usb_dashboard.api.sources import Sources, UnknownPlace


class FakeClock:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class CacheTest(unittest.TestCase):
    """The answers are kept for their window, and a failure is never kept."""

    def setUp(self):
        """Sources over counting fakes, on a hand-made clock."""
        self.clock = FakeClock()
        self.json_calls = []
        self.feed_calls = []
        self.json_answer = {"current": {"temperature_2m": 3.0}}
        self.feed_answer = ("Title", ["One"])
        self.sources = Sources(get_json=self.get_json, get_feed=self.get_feed, clock=self.clock)

    def get_json(self, url):
        """A counting fake download of JSON."""
        self.json_calls.append(url)
        if isinstance(self.json_answer, Exception):
            raise self.json_answer
        return self.json_answer

    def get_feed(self, url):
        """A counting fake download of a feed."""
        self.feed_calls.append(url)
        if isinstance(self.feed_answer, Exception):
            raise self.feed_answer
        return self.feed_answer

    def test_a_feed_is_kept_for_its_window(self):
        """Inside the window: one download. After it: a new one."""
        self.sources.feed("https://a.example/rss")
        self.clock.now += sources.FEED_SECONDS - 1
        self.sources.feed("https://a.example/rss")
        self.assertEqual(len(self.feed_calls), 1)
        self.clock.now += 2
        self.sources.feed("https://a.example/rss")
        self.assertEqual(len(self.feed_calls), 2)

    def test_each_feed_has_its_own_entry(self):
        """Two addresses are two downloads."""
        self.sources.feed("https://a.example/rss")
        self.sources.feed("https://b.example/rss")
        self.assertEqual(len(self.feed_calls), 2)

    def test_a_failed_download_is_not_kept(self):
        """The next request asks again: a dead source does not stick."""
        self.feed_answer = OSError("down")
        with self.assertRaises(OSError):
            self.sources.feed("https://a.example/rss")
        self.feed_answer = ("Title", ["One"])
        self.assertEqual(self.sources.feed("https://a.example/rss")["headlines"], ["One"])

    def test_the_weather_is_read_once_per_place_and_window(self):
        """The same coordinates inside ten minutes: one download."""
        first = self.sources.weather(48.85, 2.35)
        second = self.sources.weather(48.85, 2.35)
        self.assertEqual(first, second)
        self.assertEqual(len(self.json_calls), 1)
        self.clock.now += sources.WEATHER_SECONDS + 1
        self.sources.weather(48.85, 2.35)
        self.assertEqual(len(self.json_calls), 2)

    def test_the_sky_label_comes_from_the_weather_code(self):
        """The WMO code is turned into words; an unknown code gives a dash."""
        self.json_answer = {"current": {"temperature_2m": 1.0, "weather_code": 3,
                                        "relative_humidity_2m": 50, "wind_speed_10m": 4.0}}
        self.assertEqual(self.sources.weather(1, 1)["label"], "Overcast")
        self.json_answer = {"current": {"weather_code": 999}}
        self.assertEqual(self.sources.weather(2, 2)["label"], "—")

    def test_coordinates_out_of_range_are_refused_before_any_download(self):
        """The weather and the forecast never ask a server for an impossible place."""
        with self.assertRaises(ValueError):
            self.sources.weather(91, 0)
        with self.assertRaises(ValueError):
            self.sources.forecast(0, 181, "hourly")
        self.assertEqual(self.json_calls, [])

    def test_the_forecast_is_the_answer_for_its_kind(self):
        """Hourly and daily forecasts have their own URL and their own cache entry."""
        self.sources.forecast(1, 1, "hourly")
        self.sources.forecast(1, 1, "daily")
        self.assertEqual(len(self.json_calls), 2)
        self.assertIn("hourly=", self.json_calls[0])
        self.assertIn("daily=", self.json_calls[1])

    def test_an_unknown_forecast_kind_is_a_programming_error(self):
        """The API checks the kind first; the source refuses what it does not know."""
        with self.assertRaises(KeyError):
            self.sources.forecast(1, 1, "monthly")


class LocateTest(unittest.TestCase):
    """Finding a city by its name, once."""

    def setUp(self):
        """Sources whose geocoding answer the test chooses."""
        self.json_calls = []
        self.answer = {"results": [{"latitude": 45.7, "longitude": 4.8}]}
        self.sources = Sources(get_json=self.get_json, get_feed=lambda url: ("", []),
                               clock=FakeClock())

    def get_json(self, url):
        """The geocoding answer, counted."""
        self.json_calls.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def test_the_coordinates_of_the_first_match(self):
        """The name becomes coordinates."""
        self.assertEqual(self.sources.locate("Lyon"), (45.7, 4.8))

    def test_a_name_is_looked_up_once(self):
        """Names are remembered, whatever their case or spaces."""
        self.sources.locate("Lyon")
        self.sources.locate("  lyon ")
        self.assertEqual(len(self.json_calls), 1)

    def test_an_unknown_city_raises_unknown_place(self):
        """No match: a clear error the API turns into 404."""
        self.answer = {}
        with self.assertRaises(UnknownPlace):
            self.sources.locate("Nowhere")

    def test_an_empty_name_is_unknown(self):
        """Nothing to look up is no place."""
        with self.assertRaises(UnknownPlace):
            self.sources.locate("   ")
        self.assertEqual(self.json_calls, [])

    def test_a_failed_search_is_not_remembered(self):
        """A network error is raised and the next search asks again."""
        self.answer = OSError("down")
        with self.assertRaises(OSError):
            self.sources.locate("Lyon")
        self.answer = {"results": [{"latitude": 1, "longitude": 2}]}
        self.assertEqual(self.sources.locate("Lyon"), (1, 2))


if __name__ == "__main__":
    unittest.main()
