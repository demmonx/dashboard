"""Tests of the REST API: the routing (no socket), and one real round trip on loopback.

The routing is tested by calling Api.handle() with a path and its query, which needs
no network. A single test starts the real HTTP server on 127.0.0.1 with a free port,
to check the wire format (status, JSON, headers); it never leaves the computer.
"""

import contextlib
import io
import json
import socket
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from usb_dashboard.api import history, metrics_api
from usb_dashboard.api.metrics import Collector, Readers
from tests.api.test_metrics import FakeClock, readers


def api_with(clock=None, **changes):
    """An Api over a collector that has taken one sample of the given readings."""
    clock = clock or FakeClock()
    collector = Collector(readers(**changes), history.History(clock), clock=clock)
    collector.sample_once()
    return metrics_api.Api(collector)


class RoutingTest(unittest.TestCase):
    """Api.handle(): each endpoint's answer, status and body."""

    def test_health_says_ok(self):
        """The service answers to a health check, with its status and this computer's name."""
        with mock.patch("usb_dashboard.api.metrics_api.socket.gethostname", return_value="DESK-1"):
            self.assertEqual(api_with().handle("/health", {}),
                             (200, {"status": "ok", "hostname": "DESK-1"}))

    def test_metrics_is_the_latest_snapshot(self):
        """After a sample, the snapshot holds every figure."""
        status, body = api_with(memory=lambda: (8, 32, 25.0)).handle("/metrics", {})
        self.assertEqual(status, 200)
        self.assertEqual(body["ram"], {"used": 8, "total": 32, "percent": 25.0})
        self.assertEqual(set(body), {"cpu", "gpu", "ram", "network", "disk_io", "processes", "audio"})

    def test_metrics_before_the_first_sample_is_unavailable(self):
        """Nothing to say yet: 503, with a message, not an empty snapshot."""
        clock = FakeClock()
        api = metrics_api.Api(Collector(readers(), history.History(clock), clock=clock))
        status, body = api.handle("/metrics", {})
        self.assertEqual(status, 503)
        self.assertIn("error", body)

    def test_system_gives_the_static_facts(self):
        """The facts that do not change, once they are loaded."""
        api = api_with(static=lambda: {"cpu_name": "Ryzen"})
        api.collector._load_static()
        self.assertEqual(api.handle("/system", {}), (200, {"cpu_name": "Ryzen"}))

    def test_history_gives_the_recorded_values(self):
        """The values of one metric over the window, oldest first."""
        clock = FakeClock()
        api = api_with(clock=clock, perf=lambda: (40.0, None))
        status, body = api.handle("/history", {"metric": ["cpu"], "seconds": ["60"]})
        self.assertEqual((status, body["metric"], body["seconds"], body["values"]),
                         (200, "cpu", 60, [40.0]))

    def test_history_window_defaults_to_a_minute(self):
        """Without seconds, the last minute."""
        status, body = api_with().handle("/history", {"metric": ["ram"]})
        self.assertEqual((status, body["seconds"]), (200, 60))

    def test_history_refuses_an_unknown_metric(self):
        """Only the metrics the history keeps can be asked for."""
        status, body = api_with().handle("/history", {"metric": ["toaster"]})
        self.assertEqual(status, 400)
        self.assertIn("cpu", body["error"])

    def test_history_refuses_a_missing_metric(self):
        """The metric is required."""
        self.assertEqual(api_with().handle("/history", {})[0], 400)

    def test_history_refuses_a_window_out_of_range(self):
        """A window of zero, a negative one, or more than the kept hour, is refused."""
        api = api_with()
        for text in ("0", "-5", "abc", str(int(history.KEEP_SECONDS) + 1)):
            with self.subTest(seconds=text):
                self.assertEqual(api.handle("/history", {"metric": ["cpu"],
                                                         "seconds": [text]})[0], 400)

    def test_disk_gives_the_percent_used(self):
        """The drive as the user writes it is normalised to "C:"."""
        seen = []

        def usage(drive):
            seen.append(drive)
            return 61.0
        status, body = api_with(drive_usage=usage).handle("/disk", {"drive": ["c:\\"]})
        self.assertEqual((status, body), (200, {"drive": "C:", "percent": 61.0}))
        self.assertEqual(seen, ["C:"])

    def test_an_unavailable_drive_is_a_normal_answer(self):
        """An unplugged drive gives a null percentage, not an error."""
        def unplugged(drive):
            raise OSError("not ready")
        status, body = api_with(drive_usage=unplugged).handle("/disk", {"drive": ["E"]})
        self.assertEqual((status, body["percent"]), (200, None))

    def test_disk_refuses_anything_but_a_letter(self):
        """A drive must be one letter, optionally with its colon."""
        api = api_with()
        for text in ("", "CC", "1:", "C:D"):
            with self.subTest(drive=text):
                self.assertEqual(api.handle("/disk", {"drive": [text]})[0], 400)

    def test_an_unknown_path_is_not_found(self):
        """Anything else is 404, with a JSON message."""
        status, body = api_with().handle("/nothing", {})
        self.assertEqual(status, 404)
        self.assertIn("/nothing", body["error"])


class ServerTest(unittest.TestCase):
    """One real round trip over loopback: the wire format of the answers."""

    def setUp(self):
        """A server on a free port of this computer, with a sampled collector."""
        clock = FakeClock()
        self.collector = Collector(readers(), history.History(clock), clock=clock)
        self.collector.sample_once()
        self.server = metrics_api.make_server(self.collector, "127.0.0.1", 0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_answers_json_on_loopback(self):
        """The body is JSON, with the usual headers, and never cached."""
        with urllib.request.urlopen(self.server.url + "/health", timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(json.loads(response.read()),
                         {"status": "ok", "hostname": socket.gethostname()})

    def test_errors_are_json_too(self):
        """A 404 still carries a JSON message."""
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.server.url + "/missing", timeout=5)
        with caught.exception as error:  # closed by the with: no leaked connection
            self.assertEqual(error.code, 404)
            self.assertIn("error", json.loads(error.read()))

    def test_the_server_listens_on_loopback_only(self):
        """The address is the computer itself: the process list is not offered to the network."""
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertTrue(self.server.url.startswith("http://127.0.0.1:"))


class EmbeddedTest(unittest.TestCase):
    """start_embedded(): the service started inside the daemon, with fake hardware."""

    def test_it_starts_a_collector_and_a_server_on_a_free_port(self):
        """The collector runs, and the server gets a real port, on loopback."""
        collector_class = mock.Mock()
        with mock.patch.object(metrics_api, "Collector", collector_class), \
                mock.patch.object(metrics_api, "make_server") as make, \
                mock.patch("usb_dashboard.sensors.dispatcher.default_readers", return_value=object()), \
                mock.patch.object(metrics_api.threading, "Thread") as thread:
            server = metrics_api.start_embedded()
        collector_class.return_value.start.assert_called_once()
        make.assert_called_once()
        self.assertEqual(make.call_args[0][1:3], ("127.0.0.1", 0))
        self.assertIs(server, make.return_value)
        thread.return_value.start.assert_called_once()

    def test_lan_listens_on_every_address_on_the_default_port(self):
        """With --lan, phones and tablets can reach the port the dashboard expects."""
        with mock.patch.object(metrics_api, "Collector"), \
                mock.patch.object(metrics_api, "make_server") as make, \
                mock.patch("usb_dashboard.sensors.dispatcher.default_readers", return_value=object()), \
                mock.patch.object(metrics_api.threading, "Thread"):
            metrics_api.start_embedded(lan=True)
        self.assertEqual(make.call_args[0][1:3], ("0.0.0.0", metrics_api.DEFAULT_PORT))


class PortTest(unittest.TestCase):
    """The port of the embedded service: the default is 9000, and it can be chosen."""

    def start(self, **options):
        """Start the embedded service with fake readers and return the make_server call."""
        with mock.patch.object(metrics_api, "Collector"),                 mock.patch.object(metrics_api, "make_server") as make,                 mock.patch("usb_dashboard.sensors.dispatcher.default_readers", return_value=object()),                 mock.patch.object(metrics_api.threading, "Thread"):
            metrics_api.start_embedded(**options)
        return make.call_args[0][1:3]

    def test_the_default_port_is_9000(self):
        """The documented default."""
        self.assertEqual(metrics_api.DEFAULT_PORT, 9000)

    def test_a_chosen_port_is_used_on_the_network(self):
        """--metrics-port 9100 with --lan listens on 9100 on every address."""
        self.assertEqual(self.start(lan=True, port=9100), ("0.0.0.0", 9100))

    def test_a_chosen_port_is_used_on_this_computer(self):
        """Without --lan the port is still the one asked for."""
        self.assertEqual(self.start(port=9200), ("127.0.0.1", 9200))


class MainTest(unittest.TestCase):
    """main(): the command line starts the service and stops on Ctrl+C."""

    def test_it_serves_until_interrupted(self):
        """The service runs in this process and returns 0 on Ctrl+C."""
        server = mock.Mock(url="http://127.0.0.1:8765")
        server.serve_forever.side_effect = KeyboardInterrupt
        with mock.patch("usb_dashboard.sensors.dispatcher.default_readers", return_value=object()), \
                mock.patch.object(metrics_api, "Collector") as collector_class, \
                mock.patch.object(metrics_api, "make_server", return_value=server) as make, \
                contextlib.redirect_stdout(io.StringIO()):  # the banner is not the test's concern
            with mock.patch.object(metrics_api.pairing_notice, "watch"):
                self.assertEqual(metrics_api.main(["--port", "9000"]), 0)
        make.assert_called_once_with(collector_class.return_value, "127.0.0.1", 9000,
                                     settings_path=None, lan=False)
        collector_class.return_value.stop.assert_called_once()
        server.server_close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
