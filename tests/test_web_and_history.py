"""Tests of the web helpers and of the recorded history that the graphs draw."""

import threading
import unittest
from unittest import mock

from usb_dashboard import history, web


# The network is never touched by the tests: urlopen is replaced by a fake response
# that behaves like the real one where it matters here, namely that read(n) returns
# at most n bytes. That is what lets the size limit be tested without a server.
def response(body: bytes):
    """A fake HTTP response that can be used in a `with` block."""
    fake = mock.MagicMock()
    fake.__enter__.return_value.read.side_effect = lambda size=-1: body[:size] if size >= 0 else body
    return fake


class CheckUrlTest(unittest.TestCase):
    """Only web addresses may be opened: the address comes from the configuration."""

    def test_http_and_https_are_allowed(self):
        """Both web schemes pass, in any case."""
        self.assertEqual(web.check_url("http://example.test/a"), "http://example.test/a")
        self.assertEqual(web.check_url("HTTPS://example.test"), "HTTPS://example.test")

    def test_local_files_are_refused(self):
        """urllib would read a file:// address: that must never happen."""
        for url in ("file:///C:/Windows/win.ini", "ftp://example.test", "javascript:alert(1)",
                    "C:\\secret.txt", ""):
            with self.assertRaises(ValueError, msg=url):
                web.check_url(url)


class GetBytesTest(unittest.TestCase):
    """get_bytes(): a bounded, polite download."""

    def test_returns_the_body(self):
        """A small answer is returned whole."""
        with mock.patch.object(web.urllib.request, "urlopen", return_value=response(b"hello")):
            self.assertEqual(web.get_bytes("http://example.test"), b"hello")

    def test_sends_a_user_agent_and_a_timeout(self):
        """The request identifies the program and cannot hang for ever."""
        with mock.patch.object(web.urllib.request, "urlopen",
                               return_value=response(b"x")) as opened:
            web.get_bytes("http://example.test")
        request = opened.call_args[0][0]
        self.assertEqual(request.get_header("User-agent"), web.USER_AGENT)
        self.assertEqual(opened.call_args[1]["timeout"], web.TIMEOUT_SECONDS)

    def test_a_too_big_answer_is_refused(self):
        """An answer over the limit is an error, not a memory problem."""
        with mock.patch.object(web.urllib.request, "urlopen",
                               return_value=response(b"x" * 11)):
            with self.assertRaisesRegex(ValueError, "larger than 10"):
                web.get_bytes("http://example.test", max_bytes=10)

    def test_an_answer_exactly_at_the_limit_is_accepted(self):
        """The limit is inclusive."""
        with mock.patch.object(web.urllib.request, "urlopen",
                               return_value=response(b"x" * 10)):
            self.assertEqual(len(web.get_bytes("http://example.test", max_bytes=10)), 10)

    def test_a_forbidden_address_is_refused_before_any_request(self):
        """The check comes first: nothing is sent to a file:// address."""
        with mock.patch.object(web.urllib.request, "urlopen") as opened:
            with self.assertRaises(ValueError):
                web.get_bytes("file:///etc/passwd")
        opened.assert_not_called()

    def test_get_json_decodes_the_answer(self):
        """get_json() reads the body as JSON."""
        with mock.patch.object(web.urllib.request, "urlopen",
                               return_value=response(b'{"a": 1}')):
            self.assertEqual(web.get_json("http://example.test"), {"a": 1})


class LocateCityTest(unittest.TestCase):
    """locate_city(): from a name to coordinates."""

    def test_finds_the_first_result(self):
        """The first match of the geocoding service wins."""
        answer = {"results": [{"latitude": 45.7, "longitude": 4.8}, {"latitude": 0, "longitude": 0}]}
        fetch = mock.Mock(return_value=answer)
        self.assertEqual(web.locate_city("Lyon", fetch=fetch), (45.7, 4.8))
        self.assertIn("name=Lyon", fetch.call_args[0][0])

    def test_the_name_is_quoted(self):
        """A name with spaces or accents is safe in the address."""
        fetch = mock.Mock(return_value={"results": [{"latitude": 1, "longitude": 2}]})
        web.locate_city("Saint Etienne & co", fetch=fetch)
        self.assertIn("Saint%20Etienne%20%26%20co", fetch.call_args[0][0])

    def test_an_unknown_city_raises(self):
        """No result means no city."""
        with self.assertRaises(KeyError):
            web.locate_city("Nowhere", fetch=mock.Mock(return_value={}))


# The history is time-based, and a test that waits for real seconds is slow and
# fragile. This clock only moves when the test says so, which makes "five minutes
# later" instantaneous and exact.
class FakeTime:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class HistoryTest(unittest.TestCase):
    """History: timestamped values per metric."""

    def setUp(self):
        """An empty history on a hand-made clock."""
        self.clock = FakeTime()
        self.history = history.History(self.clock)

    def test_records_and_returns_values_in_order(self):
        """Values come back oldest first."""
        for value in (1.0, 2.0, 3.0):
            self.history.record("cpu", value)
            self.clock.now += 5
        self.assertEqual(self.history.series("cpu", 3600), [1.0, 2.0, 3.0])

    def test_only_the_requested_window_is_returned(self):
        """A shorter window drops the older values."""
        for value in (1.0, 2.0, 3.0):
            self.history.record("cpu", value)
            self.clock.now += 60
        self.assertEqual(self.history.series("cpu", 130), [2.0, 3.0])

    def test_metrics_are_independent(self):
        """Each metric has its own series."""
        self.history.record("cpu", 1.0)
        self.history.record("ram", 9.0)
        self.assertEqual(self.history.series("ram", 60), [9.0])

    def test_an_unknown_metric_is_an_error(self):
        """Only the known metrics exist."""
        with self.assertRaises(KeyError):
            self.history.record("toaster", 1.0)

    def test_memory_use_is_bounded(self):
        """Even recording for ever keeps a bounded number of values."""
        limit = int(history.KEEP_SECONDS / history.SAMPLE_SECONDS) + 10
        for index in range(limit * 2):
            self.history.record("cpu", float(index))
        self.assertEqual(len(self.history.series("cpu", 10 ** 9)), limit)

    def test_clear_forgets_everything(self):
        """clear() empties every metric."""
        self.history.record("cpu", 1.0)
        self.history.clear()
        self.assertEqual(self.history.series("cpu", 60), [])


class RateMeterTest(unittest.TestCase):
    """RateMeter: bytes per second from a growing counter."""

    def test_first_reading_gives_none(self):
        """A rate needs two readings."""
        meter = history.RateMeter(lambda: 100, FakeTime())
        self.assertIsNone(meter())

    def test_rate_is_the_difference_over_the_time(self):
        """1000 bytes in 2 seconds is 500 bytes per second."""
        clock, counter = FakeTime(), [0]
        meter = history.RateMeter(lambda: counter[0], clock)
        meter()
        clock.now += 2
        counter[0] = 1000
        self.assertEqual(meter(), 500.0)

    def test_a_reset_counter_is_not_a_negative_rate(self):
        """After a counter reset (adapter restarted) the rate is zero, not negative."""
        clock, counter = FakeTime(), [5000]
        meter = history.RateMeter(lambda: counter[0], clock)
        meter()
        clock.now += 1
        counter[0] = 10
        self.assertEqual(meter(), 0.0)

    def test_two_readings_at_the_same_instant_do_not_divide_by_zero(self):
        """The elapsed time has a floor."""
        meter = history.RateMeter(mock.Mock(side_effect=[0, 100]), FakeTime())
        meter()
        self.assertGreater(meter(), 0)


class DefaultSourcesTest(unittest.TestCase):
    """default_sources(): the figures psutil can give."""

    def test_the_sources_read_psutil(self):
        """CPU, RAM and the two network rates are there and call psutil."""
        with mock.patch.object(history.psutil, "cpu_percent", return_value=12.5), \
                mock.patch.object(history.psutil, "virtual_memory",
                                  return_value=mock.Mock(percent=40.0)), \
                mock.patch.object(history.psutil, "net_io_counters",
                                  return_value=mock.Mock(bytes_recv=1, bytes_sent=2)):
            sources = history.default_sources()
            self.assertEqual(set(sources), {"cpu", "ram", "net_down", "net_up"})
            self.assertEqual(sources["cpu"](), 12.5)
            self.assertEqual(sources["ram"](), 40.0)
            self.assertIsNone(sources["net_down"]())  # the first reading of a rate
            self.assertIsNone(sources["net_up"]())


class SamplerTest(unittest.TestCase):
    """Sampler: records the sources into a history."""

    def setUp(self):
        """A history on a hand-made clock."""
        self.history = history.History(FakeTime())

    def test_sample_once_records_every_source(self):
        """Each source gives one value."""
        sampler = history.Sampler({"cpu": lambda: 10, "ram": lambda: 20.5}, self.history)
        sampler.sample_once()
        self.assertEqual(self.history.series("cpu", 60), [10.0])
        self.assertEqual(self.history.series("ram", 60), [20.5])

    def test_a_source_with_no_value_records_nothing(self):
        """None means "no reading this time"."""
        history.Sampler({"cpu": lambda: None}, self.history).sample_once()
        self.assertEqual(self.history.series("cpu", 60), [])

    def test_a_failing_source_does_not_stop_the_others(self):
        """One broken sensor must not blank the other graphs."""
        def broken():
            raise RuntimeError("sensor")
        history.Sampler({"cpu": broken, "ram": lambda: 5}, self.history).sample_once()
        self.assertEqual(self.history.series("ram", 60), [5.0])

    # The one test with a real thread. It waits on an Event instead of sleeping, so it
    # finishes as soon as the first sample is taken, and fails (after five seconds)
    # rather than hanging if the thread never samples.
    def test_the_thread_samples_until_stopped(self):
        """run() samples, then waits; stop() ends it promptly."""
        recorded = threading.Event()
        sampler = history.Sampler({"cpu": lambda: recorded.set() or 1}, self.history,
                                  interval=60)
        sampler.start()
        self.assertTrue(recorded.wait(5))  # the first sample is taken at once
        sampler.stop()
        sampler.join(5)
        self.assertFalse(sampler.is_alive())

    def test_it_is_a_daemon_thread(self):
        """It must never keep the program alive."""
        self.assertTrue(history.Sampler({}, self.history).daemon)


if __name__ == "__main__":
    unittest.main()
