"""Tests of the forecast and news feed widgets, which read the network (faked here)."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from usb_dashboard.widgets import forecast, rss

from tests.test_widgets import options, paint, served


# The fake answers below have the shape of Open-Meteo's real ones (parallel lists
# indexed by time), with values chosen so that a test can tell which entry was
# picked: the temperature of an hourly entry is its hour of the day, and the rain
# chance is ten times its position. A wrong index then gives a visibly wrong number.
def hourly_answer(start="2026-11-30T00:00", hours=48, offset=3600):
    """An Open-Meteo hourly answer: temperature = hour of the day, rain = 10 x index."""
    first = datetime.fromisoformat(start)
    moments = [first + timedelta(hours=index) for index in range(hours)]
    return {"utc_offset_seconds": offset,
            "hourly": {"time": [m.strftime("%Y-%m-%dT%H:%M") for m in moments],
                       "temperature_2m": [float(m.hour) for m in moments],
                       "precipitation_probability": [min(100, index * 10) for index in range(hours)]}}


def daily_answer(days=8):
    """An Open-Meteo daily answer starting on Monday 30 November 2026."""
    first = datetime(2026, 11, 30)
    return {"daily": {"time": [(first + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)],
                      "temperature_2m_max": [10.0 + i for i in range(days)],
                      "temperature_2m_min": [2.0 + i for i in range(days)],
                      "precipitation_probability_max": [i * 10 for i in range(days)]}}


# A column of the forecast is picked out of an answer by pure functions, so they are
# tested directly with hand-made answers. The widget classes then only need tests for
# what is theirs: threads, retry delays and drawing.


class LocalNowTest(unittest.TestCase):
    """forecast.local_now(): the time in the city, from the service's UTC offset."""

    def test_applies_the_offset_and_drops_the_zone(self):
        """UTC 12:00 with a one-hour offset is 13:00 locally, as a naive time."""
        now = forecast.local_now({"utc_offset_seconds": 3600},
                                 datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(now, datetime(2026, 11, 30, 13, 0))
        self.assertIsNone(now.tzinfo)

    def test_a_missing_offset_means_utc(self):
        """An answer without an offset is taken as UTC."""
        now = forecast.local_now({}, datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(now.hour, 12)

    def test_defaults_to_the_current_time(self):
        """Without a given time, the real clock is used."""
        self.assertIsInstance(forecast.local_now({}), datetime)


class ColumnsTest(unittest.TestCase):
    """The pure functions that pick the columns out of an answer."""

    def test_hourly_starts_at_the_current_hour_with_a_three_hour_step(self):
        """From 14:30, columns are 14h, 17h, 20h..."""
        columns = forecast.hourly_columns(hourly_answer(), datetime(2026, 11, 30, 14, 30), 3)
        self.assertEqual([label for label, _, _ in columns], ["14h", "17h", "20h"])
        self.assertEqual(columns[0], ("14h", 14.0, 140 if False else 100))

    def test_hourly_values_are_the_ones_of_the_hour(self):
        """Temperature and rain are those of the column's own hour."""
        columns = forecast.hourly_columns(hourly_answer(), datetime(2026, 11, 30, 2, 0), 2)
        self.assertEqual(columns, [("02h", 2.0, 20), ("05h", 5.0, 50)])

    def test_hourly_runs_into_the_next_day(self):
        """Columns continue past midnight into the second day of data."""
        columns = forecast.hourly_columns(hourly_answer(), datetime(2026, 11, 30, 22, 0), 3)
        self.assertEqual([label for label, _, _ in columns], ["22h", "01h", "04h"])

    def test_hourly_stops_when_the_data_ends(self):
        """Fewer columns than asked if the answer is short."""
        columns = forecast.hourly_columns(hourly_answer(hours=6), datetime(2026, 11, 30, 4, 0), 8)
        self.assertEqual(len(columns), 1)

    def test_daily_names_the_days(self):
        """Today first, then weekday names."""
        columns = forecast.daily_columns(daily_answer(), 3)
        self.assertEqual([c[0] for c in columns], ["TODAY", "TUE", "WED"])
        self.assertEqual(columns[1], ("TUE", 11.0, 3.0, 10))


class ForecastWidgetTest(unittest.TestCase):
    """The forecast widget: its answer comes from the API, asked at each refresh."""

    def make(self, answer=None, **changes):
        """A forecast widget updated from a service that gives `answer` (None: nothing)."""
        widget = forecast.Forecast(options("forecast", **changes))
        with served(forecast=answer) as service:
            widget.update()
        widget.service = service
        return widget

    def test_coordinates_accept_a_decimal_comma(self):
        """As typed on a French keyboard."""
        widget = forecast.Forecast(options("forecast", latitude="43,6", longitude=""))
        self.assertEqual((widget.latitude, widget.longitude), (43.6, None))

    def test_the_mode_picks_hours_or_days(self):
        """Hourly by default; daily when the mode says so."""
        widget = self.make(answer={"x": 1}, city="Lyon", latitude="", longitude="")
        self.assertEqual(widget.service.places_asked, [("hourly", "Lyon", None, None)])
        daily = self.make(answer={"x": 1}, city="Lyon", mode="daily", latitude="", longitude="")
        self.assertEqual(daily.service.places_asked[0][0], "daily")

    def test_the_answer_is_kept(self):
        """What the API gives is the widget's answer."""
        self.assertEqual(self.make(answer={"x": 1}).answer, {"x": 1})

    def test_no_answer_keeps_the_previous_one(self):
        """A failed request keeps what was shown."""
        widget = self.make(answer=hourly_answer())
        with served(forecast=None):
            widget.update()
        self.assertIsNotNone(widget.answer)

    def test_no_columns_before_the_first_answer(self):
        """Nothing to show yet."""
        self.assertEqual(self.make().columns(), [])

    def test_a_malformed_answer_gives_no_columns(self):
        """An answer of an unexpected shape must not crash the screen."""
        widget = self.make()
        widget.answer = {"hourly": {}}
        self.assertEqual(widget.columns(), [])

    def test_draws_hourly_columns(self):
        """The city, then time, temperature and rain chance of each column."""
        widget = self.make(answer=hourly_answer(offset=0), city="London", count="2")
        with mock.patch.object(forecast, "local_now", return_value=datetime(2026, 11, 30, 2, 0)):
            _, texts = paint(widget)
        self.assertEqual(texts, ["LONDON", "02h", "2°", "20%", "05h", "5°", "50%"])

    def test_draws_daily_columns(self):
        """Days show the high, the low and the rain chance."""
        widget = self.make(answer=daily_answer(), city="London", mode="daily", count="2")
        _, texts = paint(widget)
        self.assertEqual(texts, ["LONDON", "TODAY", "10°", "2°", "0%", "TUE", "11°", "3°", "10%"])

    def test_without_data_it_says_so(self):
        """Before the first answer: a notice."""
        self.assertEqual(paint(self.make(city="London"))[1], ["LONDON", "forecast unavailable"])

    def test_a_missing_rain_chance_is_skipped(self):
        """The service may give null for the chance of rain."""
        answer = hourly_answer(offset=0)
        answer["hourly"]["precipitation_probability"] = [None] * 48
        widget = self.make(answer=answer, count="2")
        with mock.patch.object(forecast, "local_now", return_value=datetime(2026, 11, 30, 2, 0)):
            _, texts = paint(widget)
        self.assertNotIn("20%", texts)


# Two feeds in the two formats found in the wild. The RSS one has an empty title
# (which must be dropped), markup in a title and an escaped ampersand; real feeds
# contain all of these.
RSS_FEED = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>World News</title>
<item><title>First &amp; foremost</title></item>
<item><title>Second <b>bold</b> story</title></item>
<item><title></title></item>
<item><title>Third</title></item>
</channel></rss>"""

ATOM_FEED = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title>
<entry><title>Post one</title></entry><entry><title>Post two</title></entry></feed>"""


# The XML parser reads data from the internet, so its refusals are tested as much as
# its successes: a document with a DOCTYPE or entities is the way to make a small
# file expand into gigabytes (the "billion laughs" attack).


class ParseFeedTest(unittest.TestCase):
    """rss.parse_feed(): RSS and Atom, and what it refuses."""

    def test_rss(self):
        """Title and headlines of an RSS 2.0 feed; empty titles are dropped."""
        title, headlines = rss.parse_feed(RSS_FEED)
        self.assertEqual(title, "World News")
        self.assertEqual(headlines, ["First & foremost", "Second bold story", "Third"])

    def test_atom(self):
        """The same for an Atom feed."""
        self.assertEqual(rss.parse_feed(ATOM_FEED), ("Blog", ["Post one", "Post two"]))

    def test_entity_declarations_are_refused(self):
        """The "billion laughs" attack needs entities: documents declaring them are refused."""
        # A miniature "billion laughs": each entity is built from the previous one.
        bomb = (b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]>'
                b"<rss><channel><title>&b;</title></channel></rss>")
        with self.assertRaisesRegex(ValueError, "DOCTYPE"):
            rss.parse_feed(bomb)

    def test_the_check_is_case_insensitive(self):
        """A lower-case doctype is refused too."""
        with self.assertRaises(ValueError):
            rss.parse_feed(b"<!doctype rss><rss><channel/></rss>")

    def test_invalid_xml(self):
        """Broken XML is a ValueError, which the widget treats as "no data"."""
        with self.assertRaisesRegex(ValueError, "not a valid feed"):
            rss.parse_feed(b"<rss><channel>")

    def test_something_else_than_a_feed(self):
        """A web page is not a feed."""
        with self.assertRaisesRegex(ValueError, "not an RSS or Atom feed"):
            rss.parse_feed(b"<html><body/></html>")

    def test_an_rss_without_a_channel(self):
        """An rss element needs a channel."""
        with self.assertRaisesRegex(ValueError, "channel"):
            rss.parse_feed(b"<rss version='2.0'/>")

    def test_escaped_markup_in_a_title_is_removed(self):
        """Markup escaped in the XML (the usual way) is stripped to plain text."""
        feed = (b"<rss><channel><title>T</title><item><title>"
                b"Big &lt;b&gt;news&lt;/b&gt; &amp;amp; more</title></item></channel></rss>")
        self.assertEqual(rss.parse_feed(feed)[1], ["Big news & more"])

    def test_clean_removes_tags_entities_and_extra_spaces(self):
        """Titles are plain text, on one line."""
        self.assertEqual(rss.clean("  a <i>b</i>\n&lt;c&gt;  &amp; d "), "a b <c> & d")
        self.assertEqual(rss.clean(None), "")


class RssWidgetTest(unittest.TestCase):
    """The news widget: its headlines come from the API, asked at each refresh."""

    FEED = {"title": "World News", "headlines": ["First", "Second", "Third"]}

    def make(self, feed=FEED, **changes):
        """A news widget updated from a service that gives `feed` (None: nothing)."""
        widget = rss.Rss(options("rss", url="https://news.example/rss", **changes))
        with served(feed=feed) as service:
            widget.update()
        widget.service = service
        return widget

    def test_update_asks_the_api_for_the_feed(self):
        """The address of the widget is the one asked for."""
        self.assertEqual(self.make().service.feeds_asked, ["https://news.example/rss"])

    def test_update_keeps_the_title_and_the_headlines(self):
        """What the API reads is what the widget shows."""
        widget = self.make()
        self.assertEqual((widget.feed_title, widget.headlines), ("World News", ["First", "Second", "Third"]))

    def test_no_answer_keeps_the_old_headlines(self):
        """A feed that cannot be read leaves the last headlines on screen."""
        widget = self.make()
        with served(feed=None):
            widget.update()
        self.assertEqual(widget.headlines, ["First", "Second", "Third"])

    def test_draws_the_feed_title_and_headlines(self):
        """The title in capitals, then a bullet and a headline per line."""
        _, texts = paint(self.make())
        self.assertIn("WORLD NEWS", texts)
        self.assertIn("First", texts)

    def test_draws_up_to_ten_headlines(self):
        """The count option limits the lines, and it cannot go above ten."""
        feed = {"title": "T", "headlines": [f"Item {index}" for index in range(12)]}
        _, texts = paint(self.make(feed=feed, count="10"))
        self.assertEqual(sum(text.startswith("Item") for text in texts), 10)

    def test_the_title_option_wins(self):
        """The user can shorten the feed's own name."""
        _, texts = paint(self.make(title="News"))
        self.assertIn("NEWS", texts)

    def test_a_generic_title_before_the_first_download(self):
        """Nothing received yet: the generic title and a notice."""
        widget = rss.Rss(options("rss", url="https://news.example/rss"))
        _, texts = paint(widget)
        self.assertIn("NEWS", texts)
        self.assertIn("waiting for the feed…", texts)

    def test_long_headlines_are_cut(self):
        """A headline longer than the card is cut, not overflowing."""
        feed = {"title": "T", "headlines": ["word " * 60]}
        self.assertTrue(any(text.endswith("…") for text in paint(self.make(feed=feed))[1]))


if __name__ == "__main__":
    unittest.main()
