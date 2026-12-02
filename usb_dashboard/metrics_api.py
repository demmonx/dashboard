"""The REST API: the machine's figures, the internet data and the settings, as JSON.

    python -m usb_dashboard.metrics_api              # 127.0.0.1:9000, until Ctrl+C
    python -m usb_dashboard.metrics_api --lan        # every address of this computer (phones, tablets)

Access. This computer (a loopback address) is trusted. Any other device needs a session,
obtained by sending the pairing code shown on the computer's Settings page (see auth.py):
with --lan, every endpoint but /health and the /auth/ paths needs one, and so do the
settings in all cases. Reads on this computer alone are free.

Read endpoints (GET):

- /health                       {"status": "ok", "hostname": "this computer's name"}
- /system                       facts that do not change: cpu_name, cpu_threads,
                                cpu_base_mhz, gpu_name, ram_speed (empty until read)
- /metrics                      the latest snapshot (see metrics.Collector)
- /history?metric=cpu&seconds=600   recorded values, oldest first
                                (metric: cpu, gpu, ram, net_down or net_up)
- /disk?drive=C:                percent used of one drive (null if not available)
- /feeds?url=https://...        title and headlines of a news feed (cached 5 minutes)
- /weather?latitude=&longitude= or ?city=   current weather (cached 10 minutes)
- /forecast?latitude=&longitude=&kind=hourly|daily   the forecast (cached 10 minutes)

Settings (a session is needed unless the request comes from this computer):

- GET /settings                 the configuration document
- PUT /settings                 replaces the configuration; checked, then saved. The
                                running dashboard reads it again after a restart, except
                                for the browser's part ("web"), which is read at once.

Pairing (see auth.py):

- GET /auth/status              {"local": bool, "session": bool}
- POST /auth/request {"label"}  asks for a code: the computer shows it in a notice for two minutes
- POST /auth/pair {"code"}      a session for the device, in an HttpOnly cookie (30 days)
- GET /auth/sessions, POST /auth/sessions/revoke {"id"}   list and revoke sessions (this computer only)

Errors are JSON too: 400 for a bad value, 401 without a valid session, 404 for an
unknown path or city, 405 for a wrong method, 413 for a body that is too large, 502
when the internet source does not answer, 503 before the first sample.

Why a separate API: the dashboard, the browser and any other program read the same
figures and the same settings from one place. The server listens on 127.0.0.1 only,
unless --lan is given; the figures then reach the local network (the process list
included), and every other device needs a paired session.
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import sys
import threading
import urllib.parse
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from usb_dashboard import auth, config, history, pairing_notice, usb_catalog, web, web_files
from usb_dashboard.metrics import Collector
from usb_dashboard.sources import Sources, UnknownPlace, check_coordinates

DEFAULT_PORT = 9000
# A drive as the user writes it: "C", "C:", "c:\" all name the same drive.
DRIVE = re.compile(r"([A-Za-z]):?\\?")
# A history window: from one second up to the whole kept hour.
MAX_SECONDS = int(history.KEEP_SECONDS)
# The largest settings document accepted: a configuration is a few kilobytes.
MAX_BODY_BYTES = 1_000_000
# The paths that take GET. "/settings" is handled apart, since it also takes PUT.
GET_PATHS = {"/health", "/system", "/metrics", "/history", "/disk", "/feeds", "/weather",
             "/forecast", "/usb/catalog"}
FORECAST_KINDS = ("hourly", "daily")
# Every path of the API, read or written: the others may be files of the interface.
AUTH_PATHS = {"/auth/status", "/auth/request", "/auth/pair", "/auth/sessions",
              "/auth/sessions/revoke"}
API_PATHS = GET_PATHS | {"/settings"} | AUTH_PATHS


PAIRING_NEEDED = "a paired session is needed: pair this device with the code shown on the computer"


def _json_object(body: bytes) -> dict:
    """The JSON object of a request body; RequestError (400) if it is not one."""
    try:
        data = json.loads(body or b"null")
    except ValueError:
        raise RequestError(400, "the body is not valid JSON") from None
    if not isinstance(data, dict):
        raise RequestError(400, "the body must be a JSON object")
    return data


class RequestError(Exception):
    """A request that cannot be answered as asked: the status and the message to send."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _first(query: dict[str, list[str]], name: str) -> str | None:
    """The first value of a query parameter, or None when it is absent."""
    values = query.get(name)
    return values[0] if values else None


def _number(text: str | None, name: str) -> float:
    """A coordinate from the query (a decimal comma is accepted); RequestError if invalid."""
    if text is None:
        raise RequestError(400, f"{name} is missing")
    try:
        return float(text.replace(",", "."))
    except ValueError:
        raise RequestError(400, f"{name} must be a number") from None


class Api:
    """Answers the requests: a method, a path, its query and its body give a status and a body.

    The routing is plain methods with no socket in them, so that every endpoint can be
    tested by calling them. The HTTP layer below only translates to and from them.
    """

    def __init__(self, collector: Collector, sources: Sources | None = None,
                 sessions: auth.Sessions | None = None, pairing: auth.Pairing | None = None,
                 settings_path: Path | None = None, lan: bool = False) -> None:
        self.collector = collector
        self.sources = sources or Sources()
        # The sessions of paired devices, and the code that makes a new one.
        self.sessions = sessions if sessions is not None else auth.Sessions()
        self.pairing = pairing if pairing is not None else auth.Pairing()
        # On the local network, every answer but /health needs a session: the figures
        # include the process list. On this computer alone, reads are free.
        self.lan = lan
        # The configuration file the settings endpoint reads and writes; None means the
        # file the dashboard itself uses (config.default_path()).
        self.settings_path = settings_path

    def handle(self, path: str, query: dict[str, list[str]], *, method: str = "GET",
               body: bytes = b"", token: str | None = None, local: bool = False) -> tuple[int, dict]:
        """(HTTP status, JSON body) for a request.

        `token` is the session the request presents; `local` tells that it comes from
        this computer, which is trusted.
        """
        try:
            return self._route(path, query, method, body, token, local)
        except RequestError as error:
            return error.status, {"error": error.message}

    def _route(self, path, query, method, body, token, local) -> tuple[int, dict]:
        """Dispatch a request to its endpoint; RequestError for the refusals."""
        if path in AUTH_PATHS:
            return self._auth(path, method, body, token, local)
        if self.lan and path != "/health" and not (local or self.sessions.check(token)):
            return 401, {"error": PAIRING_NEEDED}
        if path == "/settings":
            return self._settings(method, body, token, local)
        if path not in GET_PATHS:
            return 404, {"error": f"no such path: {path}"}
        if method != "GET":
            return 405, {"error": f"{path} only accepts GET"}
        if path == "/health":
            # The name lets a browser or a phone tell which computer answered.
            return 200, {"status": "ok", "hostname": socket.gethostname()}
        if path == "/usb/catalog":
            # What the browser editor of the USB screen offers: the widget kinds and options.
            return 200, usb_catalog.describe()
        if path == "/system":
            return 200, self.collector.static()
        if path == "/metrics":
            latest = self.collector.latest()
            if latest is None:
                return 503, {"error": "no sample yet, try again in a moment"}
            return 200, latest
        if path == "/history":
            return self._history(query)
        if path == "/disk":
            return self._disk(query)
        if path == "/feeds":
            return self._feeds(query)
        if path == "/weather":
            return self._weather(query)
        return self._forecast(query)

    def _history(self, query: dict[str, list[str]]) -> tuple[int, dict]:
        """The recorded values of one metric over the last `seconds`."""
        metric = _first(query, "metric")
        if metric not in history.METRICS:
            return 400, {"error": f"metric must be one of {', '.join(history.METRICS)}"}
        text = _first(query, "seconds") or "60"
        if not text.isdigit() or not 1 <= int(text) <= MAX_SECONDS:
            return 400, {"error": f"seconds must be between 1 and {MAX_SECONDS}"}
        seconds = int(text)
        return 200, {"metric": metric, "seconds": seconds,
                     "values": self.collector.history.series(metric, seconds)}

    def _disk(self, query: dict[str, list[str]]) -> tuple[int, dict]:
        """The percent used of one drive, or null when Windows cannot read it."""
        match = DRIVE.fullmatch((_first(query, "drive") or "").strip())
        if match is None:
            return 400, {"error": "drive must be a letter, such as C:"}
        drive = f"{match.group(1).upper()}:"
        try:
            percent = self.collector.readers.drive_usage(drive)
        except OSError:
            # An unplugged USB drive, for instance: a normal answer, not a failure.
            percent = None
        return 200, {"drive": drive, "percent": percent}

    def _feeds(self, query: dict[str, list[str]]) -> tuple[int, dict]:
        """A news feed: its title and headlines."""
        url = (_first(query, "url") or "").strip()
        try:
            web.check_url(url)
        except ValueError as error:
            raise RequestError(400, str(error)) from None
        return 200, self._upstream(lambda: self.sources.feed(url), "the feed")

    def _location(self, query: dict[str, list[str]]) -> tuple[float, float]:
        """The coordinates asked for, or the ones of a city looked up by its name."""
        latitude, longitude = _first(query, "latitude"), _first(query, "longitude")
        if latitude is None and longitude is None:
            city = (_first(query, "city") or "").strip()
            if not city:
                raise RequestError(400, "give latitude and longitude, or a city")
            try:
                return self._upstream(lambda: self.sources.locate(city), "the place search")
            except UnknownPlace as error:
                raise RequestError(404, str(error)) from None
        number_lat, number_lon = _number(latitude, "latitude"), _number(longitude, "longitude")
        try:
            return check_coordinates(number_lat, number_lon)
        except ValueError as error:
            raise RequestError(400, str(error)) from None

    def _weather(self, query: dict[str, list[str]]) -> tuple[int, dict]:
        """The current weather of a place."""
        latitude, longitude = self._location(query)
        return 200, self._upstream(lambda: self.sources.weather(latitude, longitude), "the weather")

    def _forecast(self, query: dict[str, list[str]]) -> tuple[int, dict]:
        """The forecast of a place: the next hours, or the next days."""
        kind = _first(query, "kind") or "hourly"
        if kind not in FORECAST_KINDS:
            raise RequestError(400, f"kind must be one of {', '.join(FORECAST_KINDS)}")
        latitude, longitude = self._location(query)
        return 200, self._upstream(
            lambda: self.sources.forecast(latitude, longitude, kind), "the forecast")

    @staticmethod
    def _upstream(fetch, what: str):
        """The answer of an internet source; 502 if it is down or its answer is unusable."""
        try:
            return fetch()
        except (OSError, ValueError) as error:
            raise RequestError(502, f"{what} could not be fetched: {error}") from None

    def _require_access(self, token: str | None, local: bool) -> None:
        """Refuse unless the request comes from this computer or carries a session."""
        if not (local or self.sessions.check(token)):
            raise RequestError(401, PAIRING_NEEDED)

    def _auth(self, path: str, method: str, body: bytes, token: str | None,
              local: bool) -> tuple[int, dict]:
        """The pairing endpoints (see auth.py and the module's documentation)."""
        if path == "/auth/status" and method == "GET":
            return 200, {"local": local, "session": self.sessions.check(token)}
        if path == "/auth/request" and method == "POST":
            data = _json_object(body)
            if not self.pairing.request(str(data.get("label", ""))):
                return 429, {"error": "a request is already waiting on the computer: try again in a moment"}
            return 202, {"ok": True, "seconds": auth.REQUEST_SECONDS}
        if path == "/auth/pair" and method == "POST":
            data = _json_object(body)
            label = self.pairing.redeem(str(data.get("code", "")))
            if label is None:
                return 401, {"error": "the code is wrong or has expired: ask again from the device"}
            # The session travels in a cookie only: the server moves it out of this body.
            return 200, {"ok": True, "session": self.sessions.create(label)}
        if path == "/auth/sessions" and method == "GET":
            if not local:
                return 403, {"error": "the sessions are managed on the computer only"}
            return 200, {"sessions": self.sessions.listing()}
        if path == "/auth/sessions/revoke" and method == "POST":
            if not local:
                return 403, {"error": "the sessions are managed on the computer only"}
            ident = str(_json_object(body).get("id", ""))
            if not self.sessions.revoke(ident):
                return 404, {"error": "no such session"}
            return 200, {"ok": True}
        return 405, {"error": f"{path} does not accept {method}"}

    def _settings(self, method: str, body: bytes, token: str | None, local: bool) -> tuple[int, dict]:
        """Read or replace the configuration, with a session (or from this computer)."""
        if method not in ("GET", "PUT"):
            return 405, {"error": "/settings accepts GET and PUT"}
        self._require_access(token, local)
        path = self.settings_path or config.default_path()
        if method == "GET":
            return 200, config.to_document(self._read_settings(path))
        if len(body) > MAX_BODY_BYTES:
            raise RequestError(413, "the settings are too large")
        try:
            data = json.loads(body)
        except ValueError:
            raise RequestError(400, "the body is not valid JSON") from None
        if not isinstance(data, dict):
            raise RequestError(400, "the body must be a JSON object")
        try:
            settings = config.parse_document(data)
        except ValueError as error:
            raise RequestError(400, str(error)) from None
        previous = self._previous_document(path)
        config.save(settings, path)
        document = config.to_document(settings)
        # The dashboard keeps the configuration it loaded: a change outside the browser's
        # part applies at restart. The browser's part ("web") is read again at once.
        restart = previous is None or _without_web(previous) != _without_web(document)
        return 200, {"settings": document, "restart_required": restart}

    def _previous_document(self, path: Path) -> dict | None:
        """The saved configuration before a change, as a document; None if it cannot be read."""
        try:
            return config.to_document(self._read_settings(path))
        except RequestError:
            # An unreadable file is replaced by the save: the dashboard must then restart.
            return None

    @staticmethod
    def _read_settings(path: Path) -> config.Config:
        """The configuration file as it is (not checked): the defaults if there is none."""
        if not path.exists():
            return config.Config()
        try:
            return config.load(path, validate=False)
        except config.ConfigError as error:
            raise RequestError(500, f"the settings file cannot be read: {error.code}") from None


def _without_web(document: dict) -> dict:
    """The configuration document without its browser's part (the "web" section)."""
    return {key: value for key, value in document.items() if key != "web"}


def _content_length(header: str | None) -> int:
    """The length a client announces, or 0 when it is missing or not a number."""
    try:
        return max(0, int(header or 0))
    except ValueError:
        return 0


class _Handler(BaseHTTPRequestHandler):
    """Translates an HTTP request into a call to the Api, and its answer back to JSON."""

    def do_GET(self) -> None:
        """Answer a GET request: a page of the browser interface, or a data endpoint."""
        path = urllib.parse.urlsplit(self.path).path
        if path not in API_PATHS:
            file = web_files.resolve(path)
            if file is not None:
                self._file(file)
                return
        self._answer("GET", b"")

    def _file(self, file: Path) -> None:
        """Send one file of the browser interface, as it is (revalidated at each visit)."""
        data = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", web_files.content_type(file))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_PUT(self) -> None:
        """Answer a PUT request (settings). The body is read up to the limit, then checked."""
        length = _content_length(self.headers.get("Content-Length"))
        self._answer("PUT", self.rfile.read(min(length, MAX_BODY_BYTES + 1)))

    def do_POST(self) -> None:
        """Answer a POST request (the pairing endpoints), with the body read up to the limit."""
        length = _content_length(self.headers.get("Content-Length"))
        self._answer("POST", self.rfile.read(min(length, MAX_BODY_BYTES + 1)))

    def _session_token(self) -> str | None:
        """The session the request presents: its cookie, or a Bearer header (for scripts)."""
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass  # a malformed cookie header is no session
        if auth.COOKIE_NAME in cookies:
            return cookies[auth.COOKIE_NAME].value
        return auth.bearer(self.headers.get("Authorization"))

    def _answer(self, method: str, body: bytes) -> None:
        """Send the Api's answer as JSON, never cached."""
        parts = urllib.parse.urlsplit(self.path)
        local = self.client_address[0] in ("127.0.0.1", "::1")
        status, payload = self.server.api.handle(
            parts.path, urllib.parse.parse_qs(parts.query), method=method, body=body,
            token=self._session_token(), local=local)
        cookie = None
        if parts.path == "/auth/pair" and status == 200 and isinstance(payload, dict):
            session = payload.pop("session", None)
            if session:
                cookie = (f"{auth.COOKIE_NAME}={session}; Max-Age={auth.SESSION_SECONDS}; "
                          "Path=/; HttpOnly; SameSite=Strict")
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(data)))
        # The figures change every few seconds: a cached answer would be stale.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args) -> None:  # noqa: A002  (the base class's name)
        """Silent: a request every few seconds would fill the daemon's log."""


class MetricsServer(ThreadingHTTPServer):
    """The HTTP server, one thread per request, holding the Api it serves."""

    daemon_threads = True  # a request in progress must never keep the program alive

    def handle_error(self, request, client_address) -> None:
        """Report a failed request, except a client that simply went away.

        A browser that closes or abandons a connection (a page left, a phone that sleeps)
        is normal: its reset connection is not an error, and must not fill the log with
        tracebacks. Anything else is reported as usual.
        """
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)

    def __init__(self, address: tuple[str, int], api: Api) -> None:
        super().__init__(address, _Handler)
        self.api = api

    @property
    def url(self) -> str:
        """The address the dashboard uses to reach this server (always this computer)."""
        host, port = self.server_address[:2]
        # Bound to every address, the server is still reached through this computer.
        if host in ("0.0.0.0", ""):
            host = "127.0.0.1"
        return f"http://{host}:{port}"


def make_server(collector: Collector, host: str, port: int, *, settings_path: Path | None = None,
                lan: bool = False, sessions: auth.Sessions | None = None,
                pairing: auth.Pairing | None = None) -> MetricsServer:
    """A server for the collector, bound to host:port (port 0 picks a free one). Not started."""
    api = Api(collector, sessions=sessions, pairing=pairing, settings_path=settings_path, lan=lan)
    return MetricsServer((host, port), api)


def start_embedded(lan: bool = False, settings_path: Path | None = None,
                   port: int | None = None) -> MetricsServer:
    """Start the collector and the API inside this process, in background threads.

    Used by the daemon when no external service is named. On this computer only, a
    free port is picked unless `port` is given. With `lan`, the API listens on every
    address, on `port` or else the default port, so that phones and tablets can reach
    it; the dashboard still uses this computer's address.
    """
    # Imported here: the real readers load Windows libraries, which the tests and the
    # rest of this module do not need.
    from usb_dashboard import sensors

    collector = Collector(sensors.default_readers())
    collector.start()
    if port is None:
        port = DEFAULT_PORT if lan else 0
    host = "0.0.0.0" if lan else "127.0.0.1"
    server = make_server(collector, host, port, settings_path=settings_path, lan=lan)
    threading.Thread(target=server.serve_forever, name="metrics-api", daemon=True).start()
    return server


def _start_popup():
    """The notice window of the running system, started; None where it is not available (no desktop)."""
    try:
        from usb_dashboard import platform_support
        popup = platform_support.backend("popup").CornerPopup()
        popup.start()
        return popup
    except Exception:  # noqa: BLE001  (no desktop, no window: the codes are printed instead)
        return None


def main(argv: list[str] | None = None) -> int:
    """Run the service until Ctrl+C: collect the figures and serve them."""
    parser = argparse.ArgumentParser(description="Serve the figures, the internet data and the settings over a REST API.")
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to listen on (default: this computer only)")
    parser.add_argument("--lan", action="store_true",
                        help="listen on every address, for phones and tablets (they pair with a code)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help=f"port to listen on (default {DEFAULT_PORT})")
    parser.add_argument("--config", metavar="JSON", type=Path,
                        help="configuration file the settings endpoint uses (default: the usual one)")
    parser.add_argument("--no-popup", action="store_true",
                        help="print the pairing codes instead of showing them in a notice window")
    args = parser.parse_args(argv)
    from usb_dashboard import sensors

    collector = Collector(sensors.default_readers())
    collector.start()
    host = "0.0.0.0" if args.lan else args.host
    server = make_server(collector, host, args.port, settings_path=args.config, lan=args.lan)
    print(f"API on {server.url} (listening on {host})", flush=True)
    print("A device that asks to pair shows its code here, for two minutes.", flush=True)
    # The codes appear in the same notice window as the daemon's, when there is one.
    popup = None if args.no_popup else _start_popup()
    if popup is not None:
        # Imported here, with the window: the pairing codes are blue, the connection
        # alert stays red (see popup.py).
        from usb_dashboard import platform_support
        PAIRING_BACKGROUND = platform_support.backend("popup").PAIRING_BACKGROUND
        pairing_notice.watch(server.api.pairing,
                             lambda text: popup.show(text, PAIRING_BACKGROUND), popup.hide)
    else:
        pairing_notice.watch(server.api.pairing, lambda text: print(text, flush=True), lambda: None)
    print("Ctrl+C to stop", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass  # Ctrl+C is the normal way to stop
    finally:
        collector.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
