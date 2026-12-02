"""Tests of the API's internet data and settings: feeds, weather, forecasts, token, settings.

The API is called directly (Api.handle), with fake downloads and a settings file in a
temporary folder: no network, no token file of the machine, no real configuration.
"""

import json
import tempfile
import threading
import unittest
from pathlib import Path

from usb_dashboard import auth, config, history
from usb_dashboard.metrics import Collector, Readers
from usb_dashboard.metrics_api import MAX_BODY_BYTES, Api
from usb_dashboard.sources import Sources



def readers():
    """Readers that give nothing: the data routes here do not need the figures."""
    return Readers(perf=lambda: (None, None), afterburner=lambda: {}, rtss_fps=lambda: None,
                   nvidia=lambda: None, memory=lambda: None, network=lambda: None,
                   disk=lambda: None, processes=lambda: [], drive_usage=lambda drive: 0.0,
                   static=lambda: {})


class FakeClock:
    """A clock the test moves by hand (the caches are timed with it)."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class ApiTest(unittest.TestCase):
    """The Api with fake internet sources and a settings file in a temporary folder."""

    def setUp(self):
        """An Api whose downloads are recorded, and a settings path that does not exist yet."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings_file = Path(directory.name) / "config.json"
        self.downloads = []
        self.answers = {}  # URL fragment -> answer, filled by each test
        clock = FakeClock()
        self.sources = Sources(get_json=self.get_json, get_feed=self.get_feed, clock=clock)
        self.clock = clock
        self.collector = Collector(readers(), history.History(clock), clock=clock)
        # A paired device's session, made the way the pairing makes it.
        self.sessions = auth.Sessions(Path(directory.name) / "api_sessions.json", clock=clock)
        self.session = self.sessions.create("test")
        self.api = Api(self.collector, sources=self.sources, sessions=self.sessions,
                       pairing=auth.Pairing(clock=clock), settings_path=self.settings_file)

    def get_json(self, url):
        """A fake download: the answer whose key appears in the URL."""
        self.downloads.append(url)
        for fragment, answer in self.answers.items():
            if fragment in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise OSError("no answer prepared for " + url)

    def get_feed(self, url):
        """A fake feed download."""
        self.downloads.append(url)
        answer = self.answers.get("feed")
        if isinstance(answer, Exception):
            raise answer
        return answer or ("Daily news", ["First", "Second"])

    def handle(self, path, query=None, **kwargs):
        """The API's answer to a request, with the token unless the test says otherwise."""
        kwargs.setdefault("token", self.session)
        return self.api.handle(path, query or {}, **kwargs)


class FeedRouteTest(ApiTest):
    """/feeds: a news feed, checked and cached."""

    def test_the_title_and_headlines_are_served(self):
        """The feed is read and sent as JSON."""
        status, body = self.handle("/feeds", {"url": ["https://news.example/rss"]})
        self.assertEqual((status, body), (200, {"title": "Daily news",
                                                "headlines": ["First", "Second"]}))

    def test_a_local_address_is_refused_before_any_download(self):
        """Only web addresses: a file:// feed is never opened."""
        status, body = self.handle("/feeds", {"url": ["file:///C:/secret.txt"]})
        self.assertEqual(status, 400)
        self.assertEqual(self.downloads, [])

    def test_a_feed_that_fails_is_a_bad_gateway(self):
        """The source did not answer: 502, with the reason."""
        self.answers["feed"] = OSError("timed out")
        status, body = self.handle("/feeds", {"url": ["https://news.example/rss"]})
        self.assertEqual(status, 502)
        self.assertIn("timed out", body["error"])

    def test_a_feed_is_downloaded_once_for_several_requests(self):
        """The cache: a second request inside the window makes no download."""
        for _ in range(2):
            self.handle("/feeds", {"url": ["https://news.example/rss"]})
        self.assertEqual(len(self.downloads), 1)


class WeatherRouteTest(ApiTest):
    """/weather and /forecast: by coordinates, or by the name of a city."""

    CURRENT = {"current": {"temperature_2m": 12.5, "relative_humidity_2m": 80,
                           "wind_speed_10m": 9.0, "weather_code": 61}}

    def setUp(self):
        """The current weather answer is ready for the first test."""
        super().setUp()
        self.answers["forecast?latitude=48.85"] = self.CURRENT

    def test_the_current_weather_of_coordinates(self):
        """Temperature, humidity, wind, and the sky's label from its WMO code."""
        status, body = self.handle("/weather", {"latitude": ["48.85"], "longitude": ["2.35"]})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"temperature": 12.5, "humidity": 80, "wind": 9.0,
                                "label": "Light rain"})

    def test_a_decimal_comma_is_accepted(self):
        """The coordinates may be typed with a comma."""
        status, _ = self.handle("/weather", {"latitude": ["48,85"], "longitude": ["2,35"]})
        self.assertEqual(status, 200)

    def test_coordinates_out_of_range_are_refused(self):
        """A latitude of 200 is not a place."""
        status, _ = self.handle("/weather", {"latitude": ["200"], "longitude": ["2"]})
        self.assertEqual(status, 400)

    def test_a_missing_coordinate_is_refused(self):
        """Half a position is a mistake."""
        status, _ = self.handle("/weather", {"latitude": ["48.85"]})
        self.assertEqual(status, 400)

    def test_a_city_is_looked_up_then_its_weather_is_asked(self):
        """By name: the place is found once, then the weather is read."""
        self.answers["geocoding"] = {"results": [{"latitude": 48.85, "longitude": 2.35}]}
        status, _ = self.handle("/weather", {"city": ["Paris"]})
        self.assertEqual(status, 200)
        self.assertTrue(any("geocoding" in url for url in self.downloads))

    def test_an_unknown_city_is_not_found(self):
        """No place with that name: 404, not a crash."""
        self.answers["geocoding"] = {}
        status, body = self.handle("/weather", {"city": ["Nowhere"]})
        self.assertEqual(status, 404)
        self.assertIn("unknown city", body["error"])

    def test_no_city_and_no_coordinates_is_a_bad_request(self):
        """Something must say where."""
        status, _ = self.handle("/weather")
        self.assertEqual(status, 400)

    def test_a_forecast_of_hours_and_of_days(self):
        """The two kinds of forecast are the Open-Meteo answers, one URL each."""
        # Keys that only the forecast URLs contain: "&daily=" and "&hourly=".
        self.answers = {"&daily=": {"daily": {"time": []}},
                        "&hourly=": {"hourly": {"time": []}}}
        _, daily = self.handle("/forecast", {"latitude": ["48.85"], "longitude": ["2.35"],
                                             "kind": ["daily"]})
        _, hourly = self.handle("/forecast", {"latitude": ["48.85"], "longitude": ["2.35"]})
        self.assertIn("daily", daily)
        self.assertIn("hourly", hourly)  # hourly is the default kind

    def test_an_unknown_kind_is_refused(self):
        """Only hourly and daily exist."""
        status, _ = self.handle("/forecast", {"latitude": ["1"], "longitude": ["1"],
                                              "kind": ["monthly"]})
        self.assertEqual(status, 400)


class MethodAndPathTest(ApiTest):
    """Only the right methods on the right paths."""

    def test_a_read_path_refuses_put(self):
        """PUT is for the settings only."""
        status, _ = self.handle("/metrics", method="PUT", body=b"{}")
        self.assertEqual(status, 405)

    def test_an_unknown_path_is_not_found(self):
        """Still 404 with a message."""
        status, body = self.handle("/nothing-here")
        self.assertEqual(status, 404)
        self.assertIn("/nothing-here", body["error"])


class SettingsTest(ApiTest):
    """/settings: reading and replacing the configuration, with the token."""

    def document(self, **changes):
        """A valid configuration document, with some changes."""
        document = config.to_document(config.Config())
        document.update(changes)
        return document

    def put(self, document, token=None):
        """PUT a document to the settings."""
        return self.handle("/settings", method="PUT",
                           body=json.dumps(document).encode("utf-8"),
                           token=self.session if token is None else token)

    def test_reading_without_a_session_is_refused(self):
        """The settings are private: a device must pair before it reads them."""
        status, body = self.handle("/settings", token=None, local=False)
        self.assertEqual(status, 401)
        self.assertIn("paired session", body["error"])

    def test_a_wrong_token_is_refused(self):
        """Any other token is the same as none."""
        status, _ = self.handle("/settings", token="guess")
        self.assertEqual(status, 401)

    def test_no_configured_token_refuses_everything(self):
        """Without a token on the server, nobody can change the settings."""
        self.api.token = None
        status, _ = self.put(self.document(), token="anything")
        self.assertEqual(status, 401)

    def test_reading_gives_the_defaults_when_there_is_no_file(self):
        """A new installation: the default configuration."""
        status, body = self.handle("/settings")
        self.assertEqual(status, 200)
        self.assertEqual(body, config.to_document(config.Config()))

    def test_a_saved_configuration_is_read_back(self):
        """PUT then GET gives the same document, and the file now exists."""
        document = self.document(colors={"accent": "#112233"})
        status, body = self.put(document)
        self.assertEqual(status, 200)
        self.assertTrue(body["restart_required"])
        self.assertTrue(self.settings_file.exists())
        status, read_back = self.handle("/settings")
        self.assertEqual(read_back["colors"]["accent"], "#112233")

    def test_a_web_only_change_does_not_ask_for_a_restart(self):
        """The browser's part (refresh, feeds, places...) is read at once: no restart."""
        document = self.document()
        document["web"] = {"feeds": [], "places": [], "displays": [], "layouts": {},
                           "refresh_seconds": 5}
        status, body = self.put(document)
        self.assertEqual(status, 200)
        self.assertFalse(body["restart_required"])
        self.assertEqual(body["settings"]["web"]["refresh_seconds"], 5)

    def test_a_change_outside_the_web_section_asks_for_a_restart(self):
        """Pages, palette and shortcuts are read at start-up: a restart is needed."""
        document = self.document(colors={"accent": "#112233"})
        document["web"] = {"feeds": [], "places": [], "displays": [], "layouts": {},
                           "refresh_seconds": 7}
        status, body = self.put(document)
        self.assertEqual(status, 200)
        self.assertTrue(body["restart_required"])

    def test_an_invalid_configuration_is_refused_and_nothing_is_written(self):
        """Overlapping widgets are caught by the same checks as the file."""
        page = {"name": "Main", "widgets": [
            {"id": "a", "type": "ram", "x": 0, "y": 0},
            {"id": "b", "type": "ram", "x": 10, "y": 10}]}
        status, body = self.put(self.document(pages=[page]))
        self.assertEqual(status, 400)
        self.assertIn("overlap", body["error"])
        self.assertFalse(self.settings_file.exists())

    def test_text_that_is_not_json_is_refused(self):
        """The body must be a JSON document."""
        status, _ = self.handle("/settings", method="PUT", body=b"{ broken",
                                token=self.session)
        self.assertEqual(status, 400)

    def test_a_json_list_is_not_a_configuration(self):
        """The document is an object."""
        status, _ = self.handle("/settings", method="PUT", body=b"[1, 2]", token=self.session)
        self.assertEqual(status, 400)

    def test_a_body_that_is_too_large_is_refused(self):
        """The limit protects the server's memory."""
        status, _ = self.handle("/settings", method="PUT",
                                body=b" " * (MAX_BODY_BYTES + 1), token=self.session)
        self.assertEqual(status, 413)

    def test_an_unreadable_settings_file_is_a_server_error(self):
        """A broken file on disk is reported, not hidden behind the defaults."""
        self.settings_file.write_text("{ broken", encoding="utf-8")
        status, body = self.handle("/settings")
        self.assertEqual(status, 500)
        self.assertIn("cannot be read", body["error"])

    def test_the_other_method_is_refused(self):
        """Only GET and PUT on /settings."""
        status, _ = self.handle("/settings", method="DELETE", token=self.session)
        self.assertEqual(status, 405)


class LanRuleTest(ApiTest):
    """On the local network, every answer but /health needs the token."""

    def setUp(self):
        """The usual Api, switched to the network rule, with one sample of figures."""
        super().setUp()
        self.api.lan = True
        self.collector.sample_once()

    def test_health_is_open_to_everyone(self):
        """The one answer that tells a phone the service is there."""
        self.assertEqual(self.handle("/health", token=None)[0], 200)

    def test_the_figures_need_the_token_on_the_network(self):
        """The process list is not given to a stranger on the network."""
        self.assertEqual(self.handle("/metrics", token=None)[0], 401)
        self.assertEqual(self.handle("/metrics", token=self.session)[0], 200)

    def test_the_internet_data_need_the_token_too(self):
        """Feeds and weather are for the family's devices only."""
        self.assertEqual(self.handle("/feeds", {"url": ["https://a.example/rss"]}, token=None)[0], 401)

    def test_without_the_network_reads_are_free(self):
        """On this computer alone the figures are read without a token."""
        self.api.lan = False
        self.assertEqual(self.handle("/metrics", token=None)[0], 200)


class ClientTokenTest(unittest.TestCase):
    """The client sends the token, and asks the new endpoints for their answers."""

    def test_no_session_header_is_sent(self):
        """A client without a token sends none."""
        from unittest import mock
        from usb_dashboard.metrics_client import MetricsClient
        client = MetricsClient("http://127.0.0.1:8765")
        with mock.patch("usb_dashboard.metrics_client.urllib.request.urlopen",
                        side_effect=OSError("no service")) as opened:
            client.get("/health")
        self.assertFalse(opened.call_args[0][0].has_header("Authorization"))

    def test_feed_weather_and_forecast_are_read_through_the_client(self):
        """The methods the widgets use build the right requests."""
        from unittest import mock
        from usb_dashboard.metrics_client import MetricsClient
        client = MetricsClient("http://127.0.0.1:8765")
        with mock.patch.object(client, "get", return_value={"ok": 1}) as get:
            client.feed("https://a.example/rss")
            client.weather(city="Lyon")
            client.weather(latitude=45.7, longitude=4.8)
            client.forecast("daily", city="Lyon")
        self.assertEqual(get.call_args_list[0], mock.call("/feeds", url="https://a.example/rss"))
        self.assertEqual(get.call_args_list[1], mock.call("/weather", city="Lyon"))
        self.assertEqual(get.call_args_list[2], mock.call("/weather", latitude="45.7", longitude="4.8"))
        self.assertEqual(get.call_args_list[3], mock.call("/forecast", kind="daily", city="Lyon"))


class PairingRouteTest(ApiTest):
    """The pairing endpoints: a request, the code the device gives back, and the sessions."""

    def ask(self, label="phone"):
        """A device asks for a code (not from the computer)."""
        return self.handle("/auth/request", method="POST", local=False,
                           body=json.dumps({"label": label}).encode("utf-8"))

    def pair(self, code, label="phone"):
        """Send a pairing code from a device (not from the computer)."""
        return self.handle("/auth/pair", method="POST", local=False,
                           body=json.dumps({"code": code, "label": label}).encode("utf-8"))

    def test_the_status_tells_the_device_whether_it_is_paired(self):
        """No secret in the answer: only whether this device is local and has a session."""
        self.assertEqual(self.handle("/auth/status", local=False, token=None)[1],
                         {"local": False, "session": False})
        self.assertEqual(self.handle("/auth/status", local=False)[1],
                         {"local": False, "session": True})

    def test_a_request_is_accepted_and_never_answers_with_the_code(self):
        """The device learns that the computer was asked, not the code."""
        status, body = self.ask()
        self.assertEqual(status, 202)
        self.assertNotIn("code", body)

    def test_a_second_request_waits_while_the_first_is_open(self):
        """One request at a time."""
        self.ask()
        self.assertEqual(self.ask("tablet")[0], 429)

    def test_the_right_code_gives_a_session(self):
        """The code is the one the computer shows: the device receives a session."""
        self.ask()
        code = self.api.pairing.pending()[0]
        status, body = self.pair(code)
        self.assertEqual(status, 200)
        self.assertTrue(self.sessions.check(body["session"]))
        self.assertEqual(self.sessions.listing()[-1]["label"], "phone")

    def test_a_wrong_code_is_refused(self):
        """No session for a wrong code."""
        self.ask()
        status, body = self.pair("000000")
        self.assertEqual(status, 401)
        self.assertNotIn("session", body)

    def test_a_paired_device_reaches_the_settings(self):
        """With its session, a phone reads the configuration it could not read before."""
        self.ask()
        code = self.api.pairing.pending()[0]
        session = self.pair(code)[1]["session"]
        self.assertEqual(self.handle("/settings", local=False, token=session)[0], 200)

    def test_the_computer_lists_and_revokes_sessions(self):
        """The Settings page shows the paired devices, and one can be removed."""
        session = self.sessions.create("tablet")
        self.assertEqual(self.handle("/auth/sessions", local=False)[0], 403)
        listing = self.handle("/auth/sessions", local=True)[1]["sessions"]
        self.assertEqual([item["label"] for item in listing], ["test", "tablet"])
        ident = listing[1]["id"]
        self.assertEqual(self.handle("/auth/sessions/revoke", method="POST", local=True,
                                     body=json.dumps({"id": ident}).encode("utf-8"))[0], 200)
        self.assertEqual(self.handle("/settings", local=False, token=session)[0], 401)

    def test_an_unknown_session_cannot_be_revoked(self):
        """Revoking nothing is a 404, not a success."""
        status, _ = self.handle("/auth/sessions/revoke", method="POST", local=True,
                                body=b'{"id": "nope"}')
        self.assertEqual(status, 404)


class PairingCookieTest(unittest.TestCase):
    """The session travels in an HttpOnly cookie, never in the JSON answer."""

    def test_the_session_is_a_cookie_and_not_in_the_body(self):
        """A real request on loopback: the answer sets the cookie and keeps the token out of the JSON."""
        import urllib.request
        from usb_dashboard import auth as auth_module
        from usb_dashboard.metrics_api import make_server
        clock = FakeClock()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sessions = auth_module.Sessions(Path(directory.name) / "s.json", clock=clock)
        pairing = auth_module.Pairing(clock=clock)
        collector = Collector(readers(), history.History(clock), clock=clock)
        server = make_server(collector, "127.0.0.1", 0, sessions=sessions, pairing=pairing)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        ask = urllib.request.Request(server.url + "/auth/request", data=b'{"label": "phone"}',
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(ask, timeout=5) as response:
            self.assertEqual(response.status, 202)
        code = pairing.pending()[0]
        request = urllib.request.Request(
            server.url + "/auth/pair", data=json.dumps({"code": code}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            cookie = response.headers["Set-Cookie"]
            body = json.loads(response.read())
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertNotIn("session", body)
        token = cookie.split(";")[0].split("=", 1)[1]
        self.assertTrue(sessions.check(token))


class ParseDocumentTest(unittest.TestCase):
    """config.parse_document() and to_document(): the same rules as the file."""

    def test_a_document_round_trips(self):
        """to_document then parse_document gives the same configuration."""
        original = config.Config()
        original.colors["cyan"] = "#00ffff"
        self.assertEqual(config.parse_document(config.to_document(original)), original)

    def test_an_invalid_document_raises(self):
        """An unknown colour is refused, as in the file."""
        with self.assertRaises(ValueError):
            config.parse_document({"colors": {"pink": "#ffffff"}})


if __name__ == "__main__":
    unittest.main()
