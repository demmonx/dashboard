"""The browser's part of the configuration: displays, feeds, places and layouts.

It lives in the same JSON file as the dashboard's pages (config.json), under "web":

    "web": {
      "pages": 2,
      "feeds":   [{"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"}],
      "places":  [{"name": "Lyon", "city": "Lyon"},
                  {"name": "Home", "latitude": 45.75, "longitude": 4.85}],
      "displays": [
        {"id": "cpu_gauge", "kind": "metric", "source": "cpu", "style": "bar", "page": 0},
        {"id": "c_drive", "kind": "metric", "source": "disk", "style": "disk", "page": 1,
         "options": {"drive": "C:"}},
        {"id": "news", "kind": "feed", "options": {"feed": "BBC World", "count": 5}},
        {"id": "lyon", "kind": "weather", "options": {"place": "Lyon"}},
        {"id": "lyon_days", "kind": "forecast", "options": {"place": "Lyon", "mode": "daily"}},
        {"id": "cpu_info", "kind": "processor", "options": {"show_threads": false}},
        {"id": "top", "kind": "processes", "options": {"sort_by": "memory", "count": 3}}
      ],
      "layouts": {
        "desktop": [{"id": "cpu_gauge", "x": 0, "y": 0, "w": 4, "h": 3}],
        "tablet":  [{"id": "cpu_gauge", "x": 0, "y": 0, "w": 3, "h": 3}]
      },
      "refresh_seconds": 2
    }

The phone layout is not stored: the displays are stacked in their order.

check() is the one place that accepts or refuses this section, for the file and for the
API alike, so that the browser can never save something the daemon cannot read.
"""

from __future__ import annotations

import copy
import re

from usb_dashboard import web

METRIC_SOURCES = {
    # source -> the styles it can be shown in
    "cpu": ("percent", "bar", "graph", "gauge"),
    "gpu": ("percent", "bar", "graph", "gauge"),
    "ram": ("percent", "bar", "graph", "gauge"),
    "disk": ("disk",),
    "network": ("rates",),
    "disk_io": ("rates",),
}
FORECAST_MODES = ("hourly", "daily")
# The kinds that show the machine's figures (the same ones as the USB screen's widgets),
# with the options each one accepts and their defaults. Every option is a true/false
# switch, except the process ranking's sort_by and count (see _processes_options) and
# the drive letter of the drive kind (see _check_display).
# An option name that is not listed here is refused, so that a typo cannot silently do nothing.
# show_usage combines the usage with the details of the same block: one display per
# component instead of one display per metric.
FLAG_KINDS = {
    "processor": {"show_usage": True, "show_frequency": True, "show_temperature": True,
                  "show_threads": True},
    "graphics": {"show_usage": True, "show_frequency": True, "show_temperature": True,
                 "show_fan": True, "show_fps": True},
    # show_speed is the RAM's configured speed (read once at start-up, not per refresh).
    "memory": {"show_usage": True, "show_used": True, "show_speed": True},
    # show_rates: the download and upload rates; show_address: this computer's local address.
    "network": {"show_rates": True, "show_address": True},
    "audio": {"show_output": True, "show_input": True},
}
# The switches of the drive kind; its drive letter is an option of its own.
DRIVE_FLAGS = {"show_usage": True, "show_io": True}
# The kinds whose usage can be shown in several styles (usage_style). Each one stores the
# style next to its switches, so the browser always knows which view to draw.
USAGE_KINDS = ("processor", "graphics", "memory", "drive")
USAGE_STYLES = ("bar", "percent", "gauge", "graph")
DEFAULT_USAGE_STYLE = "bar"
# Every kind a display can have, in the order the error message lists them.
KIND_NAMES = ("processor", "graphics", "memory", "drive", "network", "audio", "processes",
              "metric", "feed", "weather", "forecast")
SORT_KEYS = ("cpu", "memory")  # the rankings the collector computes
DEFAULT_SORT = "cpu"
DEFAULT_PROCESS_COUNT = 5
LAYOUT_NAMES = ("desktop", "tablet")  # the phone layout is derived, see above
ID = re.compile(r"[a-z][a-z0-9_-]{0,39}$")
NAME_MAX = 60
COUNT_RANGE = (1, 10)
# How often the browser asks for the figures, in seconds. Faster than a second only
# adds load on the computer being measured; slower than a minute the figures are stale.
REFRESH_RANGE = (1, 60)
DEFAULT_REFRESH_SECONDS = 2
# The dashboard's pages, swiped left and right. Five is the most the browser lays out;
# a display stores its page as an index, from 0 for the first page.
PAGE_RANGE = (1, 5)
DEFAULT_PAGES = 1
DEFAULT_PAGE = 0
# A grid of 12 columns on the desktop, 8 on a tablet: the widest a display can be.
COLUMNS = {"desktop": 12, "tablet": 8}


# The USB screen editor is hidden until the owner turns it on in Settings.
DEFAULT_USB_SCREEN = False


def default() -> dict:
    """An empty browser section: nothing configured yet."""
    return {"feeds": [], "places": [], "displays": [], "layouts": {},
            "refresh_seconds": DEFAULT_REFRESH_SECONDS, "pages": DEFAULT_PAGES,
            "usb_screen": DEFAULT_USB_SCREEN}


def check(section) -> dict:
    """The section, checked and normalised; ValueError with a message if it is not valid."""
    if not isinstance(section, dict):
        raise ValueError("web must be an object")
    unknown = set(section) - {"feeds", "places", "displays", "layouts", "refresh_seconds", "pages",
                              "usb_screen"}
    if unknown:
        raise ValueError(f"web: unknown part {sorted(unknown)[0]!r}")
    feeds = _list(section, "feeds")
    places = _list(section, "places")
    displays = _list(section, "displays")
    pages = _pages(section.get("pages", DEFAULT_PAGES))
    feed_names = _names(feeds, "feed", check_feed)
    place_names = _names(places, "place", check_place)
    display_ids = set()
    checked = []
    for item in displays:
        # The page is checked against the count above, so lowering the count refuses a
        # display left on a page that no longer exists.
        display = _check_display(item, feed_names, place_names, pages)
        if display["id"] in display_ids:
            raise ValueError(f"two displays have the identifier {display['id']!r}")
        display_ids.add(display["id"])
        checked.append(display)
    layouts = _check_layouts(section.get("layouts", {}), display_ids)
    refresh = _refresh_seconds(section.get("refresh_seconds", DEFAULT_REFRESH_SECONDS))
    return {"feeds": [dict(item) for item in feeds], "places": [dict(item) for item in places],
            "displays": checked, "layouts": layouts, "refresh_seconds": refresh, "pages": pages,
            "usb_screen": _switch(section.get("usb_screen", DEFAULT_USB_SCREEN), "web.usb_screen")}


def _switch(value, name: str) -> bool:
    """A yes-or-no setting: a real boolean, anything else is refused."""
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be true or false")
    return value


def _pages(value) -> int:
    """The number of dashboard pages, a whole number within PAGE_RANGE."""
    # A bool is an int in Python, but true is not a page count: refuse it, like the refresh.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("web.pages must be a whole number of pages")
    if not PAGE_RANGE[0] <= value <= PAGE_RANGE[1]:
        raise ValueError(f"web.pages must be between {PAGE_RANGE[0]} and {PAGE_RANGE[1]}")
    return value


def _page(value, identifier: str, pages: int) -> int:
    """The page a display sits on: a whole number from 0 to the last page of the dashboard."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"display {identifier!r}: page must be a whole number")
    if not 0 <= value < pages:
        # Named with the count, so that the user knows which page to move the display to.
        raise ValueError(f"display {identifier!r}: page {value} does not exist "
                         f"(the dashboard has {pages} page{'s' if pages > 1 else ''}, "
                         f"numbered 0 to {pages - 1})")
    return value


def _refresh_seconds(value) -> int:
    """The refresh interval of the browser, a whole number of seconds within REFRESH_RANGE."""
    # A bool is an int in Python, but true is not a number of seconds: refuse it.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("web.refresh_seconds must be a whole number of seconds")
    if not REFRESH_RANGE[0] <= value <= REFRESH_RANGE[1]:
        raise ValueError(f"web.refresh_seconds must be between {REFRESH_RANGE[0]} "
                         f"and {REFRESH_RANGE[1]}")
    return value


def _list(section: dict, key: str) -> list:
    """The list under `key` (empty when absent); ValueError for any other type."""
    value = section.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"web.{key} must be a list")
    return value


def _names(items: list, what: str, check_item) -> set[str]:
    """Check each item with `check_item` and that names are unique and not empty."""
    names = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"each {what} must be an object")
        check_item(item)
        name = _text(item.get("name", ""), f"{what} name", NAME_MAX)
        if name in names:
            raise ValueError(f"two {what}s are called {name!r}")
        names.add(name)
    return names


def _text(value, what: str, limit: int) -> str:
    """A non-empty text of at most `limit` characters, stripped."""
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    text = value.strip()
    if not text:
        raise ValueError(f"{what} is empty")
    if len(text) > limit:
        raise ValueError(f"{what} is longer than {limit} characters")
    return text


def check_feed(item: dict) -> None:
    """A feed needs a name and a web address (http or https only)."""
    _text(item.get("name", ""), "feed name", NAME_MAX)
    try:
        web.check_url(_text(item.get("url", ""), "feed address", 2000))
    except ValueError as error:
        raise ValueError(f"feed {item.get('name')!r}: {error}") from None


def check_place(item: dict) -> None:
    """A place is a city name, or a pair of coordinates."""
    _text(item.get("name", ""), "place name", NAME_MAX)
    if "city" in item:
        _text(item["city"], f"place {item.get('name')!r}: city", NAME_MAX)
        return
    try:
        latitude, longitude = float(item["latitude"]), float(item["longitude"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"place {item.get('name')!r} needs a city, or a latitude and a longitude") from None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError(f"place {item.get('name')!r}: coordinates out of range")


def _check_display(item, feed_names: set[str], place_names: set[str], pages: int = DEFAULT_PAGES) -> dict:
    """One display of the section, with what its kind needs and the page it sits on."""
    if not isinstance(item, dict):
        raise ValueError("each display must be an object")
    identifier = _text(item.get("id", ""), "display identifier", 40)
    if not ID.match(identifier):
        raise ValueError(f"invalid display identifier: {identifier!r} "
                         "(lowercase letters, digits, - and _, starting with a letter)")
    kind = item.get("kind")
    options = item.get("options", {})
    if not isinstance(options, dict):
        raise ValueError(f"display {identifier!r}: options must be an object")
    # Every display has a page, so an old file without the key loads on the first page.
    page = _page(item.get("page", DEFAULT_PAGE), identifier, pages)
    result = {"id": identifier, "kind": kind, "page": page}
    if kind == "metric":
        source, style = item.get("source"), item.get("style")
        if source not in METRIC_SOURCES:
            raise ValueError(f"display {identifier!r}: unknown source {source!r} "
                             f"(valid: {', '.join(METRIC_SOURCES)})")
        if style not in METRIC_SOURCES[source]:
            raise ValueError(f"display {identifier!r}: {source} cannot be shown as {style!r} "
                             f"(valid: {', '.join(METRIC_SOURCES[source])})")
        result.update(source=source, style=style)
        if source == "disk":
            result["options"] = {"drive": _drive(options.get("drive", "C:"), identifier)}
    elif kind == "feed":
        feed = _reference(options, "feed", feed_names, identifier)
        result["options"] = {"feed": feed, "count": _count(options.get("count", 5), identifier)}
    elif kind in ("weather", "forecast"):
        place = _reference(options, "place", place_names, identifier)
        result["options"] = {"place": place}
        if kind == "forecast":
            mode = options.get("mode", "hourly")
            if mode not in FORECAST_MODES:
                raise ValueError(f"display {identifier!r}: mode must be hourly or daily")
            result["options"]["mode"] = mode
    elif kind == "drive":
        result["options"] = _drive_options(options, identifier)
    elif kind in FLAG_KINDS:
        # Audio has no usage, so only the kinds listed in USAGE_KINDS get a usage_style.
        if kind in USAGE_KINDS:
            result["options"] = _usage_options(options, FLAG_KINDS[kind], identifier)
        else:
            result["options"] = _flags(options, FLAG_KINDS[kind], identifier)
    elif kind == "processes":
        result["options"] = _processes_options(options, identifier)
    else:
        raise ValueError(f"display {identifier!r}: unknown kind {kind!r} "
                         f"(valid: {', '.join(KIND_NAMES)})")
    return result


def _drive_options(options: dict, identifier: str) -> dict:
    """The options of a drive display: its letter (default C:), its style and the two switches."""
    # The letter is checked apart from the switches, which _flags would refuse as unknown.
    _known_options(options, ("drive", "usage_style", *DRIVE_FLAGS), identifier)
    drive = _drive(options.get("drive", "C:"), identifier)
    switches = {name: value for name, value in options.items() if name != "drive"}
    return {"drive": drive, **_usage_options(switches, DRIVE_FLAGS, identifier)}


def _usage_options(options: dict, flags: dict, identifier: str) -> dict:
    """The switches of a figure display, plus its usage_style (bar when none is given).

    The style is not a switch: it is taken out before the switches are checked, so that
    _flags does not refuse it as a value that is not true or false.
    """
    switches = {name: value for name, value in options.items() if name != "usage_style"}
    result = _flags(switches, flags, identifier)
    result["usage_style"] = _usage_style(options.get("usage_style", DEFAULT_USAGE_STYLE), identifier)
    return result


def _usage_style(value, identifier: str) -> str:
    """One of the usage styles (bar, percent, gauge, graph), as text; anything else is refused."""
    # Checked as text first: a list or a number is not a style, whatever it compares to.
    if not isinstance(value, str) or value not in USAGE_STYLES:
        raise ValueError(f"display {identifier!r}: usage_style must be one of "
                         f"{', '.join(USAGE_STYLES)} (got {value!r})")
    return value


def _known_options(options: dict, valid: tuple | dict, identifier: str) -> None:
    """Refuse an option name the kind does not have, naming the valid ones."""
    unknown = set(options) - set(valid)
    if unknown:
        raise ValueError(f"display {identifier!r}: unknown option {sorted(unknown)[0]!r} "
                         f"(valid: {', '.join(valid)})")


def _flags(options: dict, defaults: dict, identifier: str) -> dict:
    """The true/false options of a display, with every option filled in from its default."""
    _known_options(options, defaults, identifier)
    result = {}
    for name, default in defaults.items():
        value = options.get(name, default)
        # bool is checked first: JSON true is a boolean, but "true" or 1 are not.
        if not isinstance(value, bool):
            raise ValueError(f"display {identifier!r}: {name} must be true or false")
        result[name] = value
    return result


def _processes_options(options: dict, identifier: str) -> dict:
    """The options of the process ranking: the sort key and how many rows (1 to 10)."""
    _known_options(options, ("sort_by", "count"), identifier)
    sort_by = options.get("sort_by", DEFAULT_SORT)
    if sort_by not in SORT_KEYS:
        raise ValueError(f"display {identifier!r}: sort_by must be cpu or memory")
    count = options.get("count", DEFAULT_PROCESS_COUNT)
    # Strict here, unlike the headline count: a bool is an int in Python, and "3" or
    # 2.5 are not whole numbers of rows, so only a real integer is accepted.
    if isinstance(count, bool) or not isinstance(count, int):
        raise ValueError(f"display {identifier!r}: count must be a whole number")
    return {"sort_by": sort_by, "count": _count(count, identifier)}


def _reference(options: dict, key: str, known: set[str], identifier: str) -> str:
    """The name of a feed or a place the display uses; it must exist."""
    name = _text(options.get(key, ""), f"display {identifier!r}: {key}", NAME_MAX)
    if name not in known:
        raise ValueError(f"display {identifier!r}: no {key} called {name!r}")
    return name


def _drive(value, identifier: str) -> str:
    """A drive letter, written as "C:"."""
    # Only text is a letter: str() of a number or a list could otherwise look like one.
    if not isinstance(value, str):
        raise ValueError(f"display {identifier!r}: invalid drive {value!r} (for example C:)")
    match = re.fullmatch(r"([A-Za-z]):?\\?", value.strip())
    if match is None:
        raise ValueError(f"display {identifier!r}: invalid drive {value!r} (for example C:)")
    return f"{match.group(1).upper()}:"


def _count(value, identifier: str) -> int:
    """A number of headlines, within the range the dashboard supports."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"display {identifier!r}: count must be a whole number") from None
    if not COUNT_RANGE[0] <= number <= COUNT_RANGE[1]:
        raise ValueError(f"display {identifier!r}: count must be between "
                         f"{COUNT_RANGE[0]} and {COUNT_RANGE[1]}")
    return number


def _check_layouts(layouts, display_ids: set[str]) -> dict:
    """The stored positions for the desktop and the tablet, on their grids."""
    if not isinstance(layouts, dict):
        raise ValueError("web.layouts must be an object")
    unknown = set(layouts) - set(LAYOUT_NAMES)
    if unknown:
        raise ValueError(f"web.layouts: unknown layout {sorted(unknown)[0]!r}")
    result = {}
    for name, items in layouts.items():
        if not isinstance(items, list):
            raise ValueError(f"web.layouts.{name} must be a list")
        checked = []
        for item in items:
            checked.append(_check_position(item, name, display_ids))
        result[name] = checked
    return result


def _check_position(item, layout: str, display_ids: set[str]) -> dict:
    """One display's rectangle on a grid: whole numbers, inside the grid, on a known display."""
    if not isinstance(item, dict):
        raise ValueError(f"web.layouts.{layout}: each position must be an object")
    identifier = item.get("id")
    if identifier not in display_ids:
        raise ValueError(f"web.layouts.{layout}: no display called {identifier!r}")
    values = {}
    for key in ("x", "y", "w", "h"):
        value = item.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f"web.layouts.{layout}, {identifier!r}: {key} must be a whole number")
        values[key] = value
    columns = COLUMNS[layout]
    if values["w"] < 1 or values["h"] < 1 or values["x"] + values["w"] > columns:
        raise ValueError(f"web.layouts.{layout}, {identifier!r}: outside the {columns}-column grid")
    return {"id": identifier, **values}


def copy_default() -> dict:
    """A fresh copy of the empty section (for the defaults of a configuration)."""
    return copy.deepcopy(default())
