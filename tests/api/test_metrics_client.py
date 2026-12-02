"""Tests of the client the widgets use: requests, cache, timeouts and the fallbacks.

urlopen is replaced by a fake answer, so no socket is opened; the clock is moved by
hand to test the cache.
"""

import unittest
import urllib.error
from unittest import mock

from usb_dashboard.api import metrics_client
from usb_dashboard.api.metrics_client import MetricsClient


def response(body: bytes):
    """A fake HTTP response that can be used in a `with` block (read(n) gives at most n bytes)."""
    fake = mock.MagicMock()
    fake.__enter__.return_value.read.side_effect = lambda size=-1: body[:size] if size >= 0 else body
    return fake


class FakeTime:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class RequestTest(unittest.TestCase):
    """MetricsClient.get(): what is asked, and what comes back."""

    def setUp(self):
        """A client on a hand-made clock, with its reports collected."""
        self.clock = FakeTime()
        self.reports = []
        self.client = MetricsClient("http://127.0.0.1:8765/", clock=self.clock,
                                    report=self.reports.append)

    def test_the_answer_is_decoded_json(self):
        """The body becomes a dictionary."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(b'{"status": "ok"}')):
            self.assertEqual(self.client.get("/health"), {"status": "ok"})

    def test_the_address_and_parameters_are_built_and_a_timeout_is_set(self):
        """The base address has no trailing slash; the parameters are in the query."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(b"{}")) as opened:
            self.client.get("/history", metric="cpu", seconds=60)
        url = opened.call_args[0][0].full_url
        self.assertEqual(url, "http://127.0.0.1:8765/history?metric=cpu&seconds=60")
        self.assertEqual(opened.call_args[1]["timeout"], metrics_client.TIMEOUT_SECONDS)

    def test_an_unreachable_service_gives_none_and_one_report(self):
        """No connection: None for the widget, and one line in the log, not one per refresh."""
        failure = urllib.error.URLError("connection refused")
        with mock.patch.object(metrics_client.urllib.request, "urlopen", side_effect=failure):
            self.assertIsNone(self.client.get("/metrics"))
            self.clock.now += 10
            self.assertIsNone(self.client.get("/metrics"))
        self.assertEqual(len(self.reports), 1)
        self.assertIn("unreachable", self.reports[0])

    def test_after_a_failure_no_other_request_is_made_for_a_while(self):
        """A dead service costs one timeout, not one per figure of the refresh."""
        failure = urllib.error.URLError("timed out")
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               side_effect=failure) as opened:
            self.client.get("/metrics")
            self.assertIsNone(self.client.get("/system"))  # another path, same refresh
            self.assertIsNone(self.client.get("/disk", drive="C:"))
        self.assertEqual(opened.call_count, 1)
        self.assertEqual(len(self.reports), 1)  # still reported once

    def test_the_service_is_asked_again_after_the_pause(self):
        """Once the pause is over, the next request is a real one, and success clears it."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               side_effect=[urllib.error.URLError("down"),
                                            response(b'{"status": "ok"}')]) as opened:
            self.client.get("/metrics")
            self.clock.now += metrics_client.RETRY_SECONDS + 0.1
            self.assertEqual(self.client.get("/health"), {"status": "ok"})
        self.assertEqual(opened.call_count, 2)
        self.assertEqual(self.reports[-1], "metrics service reachable")

    def test_coming_back_is_reported_once(self):
        """The service returns: one line saying so."""
        answers = [urllib.error.URLError("down"), response(b"{}")]
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               side_effect=lambda *a, **k: _next(answers)):
            self.client.get("/metrics")
            self.clock.now += metrics_client.RETRY_SECONDS + 0.1  # the pause is over
            self.client.get("/system")
        self.assertEqual(self.reports[-1], "metrics service reachable")
        self.assertEqual(len(self.reports), 2)

    def test_a_broken_answer_is_none(self):
        """Text that is not JSON gives None, as a missing service does."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(b"<html>")):
            self.assertIsNone(self.client.get("/metrics"))

    def test_an_oversized_answer_is_refused(self):
        """An answer over the limit is not read whole."""
        huge = b"[" + b"0," * (metrics_client.MAX_BYTES // 2) + b"0]"
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(huge)):
            self.assertIsNone(self.client.get("/metrics"))

    def test_answers_are_reused_for_a_moment(self):
        """The widgets of one refresh share one request."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(b'{"n": 1}')) as opened:
            self.client.get("/metrics")
            self.clock.now += metrics_client.CACHE_SECONDS / 2
            self.client.get("/metrics")
        self.assertEqual(opened.call_count, 1)

    def test_an_old_answer_is_asked_again(self):
        """After the cache window, a new request is made."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(b"{}")) as opened:
            self.client.get("/metrics")
            self.clock.now += metrics_client.CACHE_SECONDS + 0.1
            self.client.get("/metrics")
        self.assertEqual(opened.call_count, 2)

    def test_different_requests_are_not_mixed_up(self):
        """The cache is per request, parameters included."""
        with mock.patch.object(metrics_client.urllib.request, "urlopen",
                               return_value=response(b"{}")) as opened:
            self.client.get("/disk", drive="C:")
            self.client.get("/disk", drive="D:")
        self.assertEqual(opened.call_count, 2)


def _next(answers):
    """The next fake answer, or a failure if the test asked too often."""
    answer = answers.pop(0)
    if isinstance(answer, BaseException):
        raise answer
    return answer


class FiguresTest(unittest.TestCase):
    """The typed methods: each gives its figure, or the fallback when there is none."""

    def setUp(self):
        """A client whose service answers come from a dictionary the test fills."""
        self.answers = {}
        self.client = MetricsClient("http://127.0.0.1:8765")
        patcher = mock.patch.object(self.client, "get",
                                    side_effect=lambda path, **params: self.answers.get(path))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_metrics_and_system(self):
        """The snapshot as it is; the facts, or an empty dictionary."""
        self.answers["/metrics"] = {"cpu": {"usage": 1.0}}
        self.assertEqual(self.client.metrics(), {"cpu": {"usage": 1.0}})
        self.assertEqual(self.client.system(), {})

    def test_history_is_a_list_and_empty_when_unknown(self):
        """The values of the answer, or nothing."""
        self.answers["/history"] = {"values": [1.0, 2.0]}
        self.assertEqual(self.client.history("cpu", 60), [1.0, 2.0])
        self.answers.clear()
        self.assertEqual(self.client.history("cpu", 60), [])

    def test_disk_percent(self):
        """The percentage of the drive, or None."""
        self.answers["/disk"] = {"drive": "C:", "percent": 61.0}
        self.assertEqual(self.client.disk_percent("C:"), 61.0)
        self.answers.clear()
        self.assertIsNone(self.client.disk_percent("C:"))


class ConfigurationTest(unittest.TestCase):
    """The client the widgets use: configured by the daemon, or the default address."""

    def test_configure_sets_the_client_the_widgets_use(self):
        """After configure(), default() is that client."""
        with mock.patch.object(metrics_client, "_client", None):
            configured = metrics_client.configure("http://10.0.0.2:9000")
            self.assertIs(metrics_client.default(), configured)
            self.assertEqual(configured.base_url, "http://10.0.0.2:9000")

    def test_without_configuration_the_default_address_is_used(self):
        """A widget built before any configuration still has a service to ask."""
        with mock.patch.object(metrics_client, "_client", None):
            self.assertEqual(metrics_client.default().base_url, metrics_client.DEFAULT_URL)


if __name__ == "__main__":
    unittest.main()
