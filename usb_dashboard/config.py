"""Dashboard settings, stored in one JSON file (config.json by default).

    {
      "version": 1,
      "colors": {"accent": "#ff6b1a"},
      "hotkeys": {"next_page": "ctrl+alt+right", "previous_page": "ctrl+alt+left"},
      "pages": [
        {"name": "Main", "hotkey": "ctrl+alt+1", "widgets": [
          {"id": "clock", "type": "clock", "x": 0, "y": 0,
           "options": {"timezone": "Europe/London", "show_date": true}}
        ]},
        {"name": "Games", "hotkey": "", "widgets": []}
      ]
    }

The dashboard has one or more pages, each a full screen of widgets, shown one at a
time. Keyboard shortcuts (global: they work whatever program has the focus) go to
the next or previous page, or straight to a page (its `hotkey` field).

Each widget is an instance of a kind (see catalog.py), with an id of your choice
(unique within its page), a position and values for the options of its kind. Add or
remove widgets to change what the dashboard shows; the same kind can be used several
times. Everything is optional: a missing option keeps its default value.

One file is read at run time. The XML files of the previous format (config.xml and
config.local.xml) are still read when no JSON file is beside them, and
`python -m usb_dashboard.config migrate` converts them once: the JSON file then
takes over and the XML is ignored. Saving always writes JSON.

load() must be called before the palette module is imported, since colours are
read once, at import. Otherwise the default file is loaded on first use.

Structure of this module:

1. the data classes (WidgetConfig, Config) and their validation (Config.check);
2. load(), save() and migrate(), the entry points;
3. the JSON reader and writer;
4. the XML reader of the previous format.

Validation is separate from parsing on purpose: the graphical editor builds a
Config from its form and calls the same check() before writing, so a file that
the editor saves is always a file that load() accepts.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import ImageColor

from usb_dashboard import catalog
from usb_dashboard import hotkeys
from usb_dashboard import layout
from usb_dashboard import web, web_settings

# config.json sits at the root of the project, next to the package. It is the shared
# configuration, committed with the code: neutral settings that suit anybody (UTC,
# London...).
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config.json"
# config.local.json, next to it, is the owner's own configuration (their city, time
# zone, layout...). It is ignored by git, so private settings are never published,
# and it takes precedence over config.json whenever it exists.
LOCAL_PATH = DEFAULT_PATH.with_name("config.local.json")
# The XML files of the previous format: read when no JSON file is beside them, and
# converted by migrate().
LEGACY_DEFAULT_PATH = DEFAULT_PATH.with_suffix(".xml")
LEGACY_LOCAL_PATH = LOCAL_PATH.with_suffix(".xml")
# The version of the JSON format, written in every file. A file of another version is
# refused rather than misread.
FORMAT_VERSION = 1


def default_path() -> Path:
    """The configuration file used when none is named: the first one that exists.

    The owner's file comes before the shared one, and a JSON file before the XML file
    of the same level. The daemon, the editor and the start-up task all go through
    this, so they always agree on which file is the real one. A path given with
    --config always wins. Without any file, the shared JSON path is returned, which
    is where the defaults would be saved.
    """
    for candidate in (LOCAL_PATH, LEGACY_LOCAL_PATH, DEFAULT_PATH, LEGACY_DEFAULT_PATH):
        if candidate.exists():
            return candidate
    return DEFAULT_PATH

# The palette. The keys are the colour names allowed in the file and in the
# editor; the values are used when a colour is not set.
DEFAULT_COLORS = {
    "bg": "#0a0e11",
    "card": "#18232a",
    "line": "#2c3d47",
    "text": "#e6eef2",
    "muted": "#8fa3af",
    "accent": "#ff6b1a",
    "cyan": "#6fd6e8",  # secondary information
    "success": "#7fd69a",
    "warning": "#f2c14e",
    "error": "#ff7b72",
}

# Widget ids end up as XML attributes and in messages: keep them simple.
ID_PATTERN = re.compile(r"[a-z][a-z0-9_]*$")


class ConfigError(SystemExit):
    """Invalid configuration file (a SystemExit: stops with the message).

    Deriving from SystemExit means a program that does not catch it simply stops
    and prints the message, without a traceback: the user needs to read "line 3
    of config.xml is wrong", not a stack of function calls.
    """


@dataclass
class WidgetConfig:
    """One widget: an instance of a kind of widget, with its position and options."""

    id: str
    type: str
    x: int
    y: int
    options: dict[str, bool | str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Fill in the options that were not given, so that every widget always
        # has a value for every option of its kind and widgets never need to
        # check for missing ones.
        self.options = {**catalog.default_options(self.type), **self.options}

    def box(self) -> layout.Box:
        """The widget's rectangle on the screen (its kind gives the size)."""
        return layout.Box(self.x, self.y, *catalog.TYPES[self.type].size)


def default_widgets() -> list[WidgetConfig]:
    """The widgets of a new configuration (a copy: callers may change them)."""
    return [WidgetConfig(*widget) for widget in catalog.DEFAULT_WIDGETS]


# The actions a shortcut can trigger, with the shortcut used when the file does not
# say. Shortcuts that jump straight to a given page are set on the page itself (the
# editor shows them in the Shortcuts tab with the others).
# The timer shortcuts have no default: a combination chosen for the user could clash
# with one of their programs, and not everybody has a timer. A file written before
# an action existed simply lacks it, and gets the default: old files keep loading.
HOTKEY_ACTIONS = {"next_page": "ctrl+alt+right", "previous_page": "ctrl+alt+left",
                  "timer_toggle": "", "timer_pause": "", "timer_resume": "",
                  "timer_reset": "", "timer_more_minutes": "", "timer_fewer_minutes": ""}

# What the editor's Shortcuts tab calls each action, and how it groups them. They are
# here, and not in the editor, so that a test can check that no action lacks a label
# or a group (the editor itself needs a screen, and is not tested).
HOTKEY_LABELS = {
    "next_page": "Next page", "previous_page": "Previous page",
    "timer_toggle": "Start / pause (one key)", "timer_pause": "Pause",
    "timer_resume": "Resume", "timer_reset": "Reset",
    "timer_more_minutes": "More minutes", "timer_fewer_minutes": "Fewer minutes",
}
# "Pages" has one more row in the editor for each page (the shortcut that jumps straight
# to it), which is stored on the page itself and so does not appear here.
HOTKEY_GROUPS = {
    "Pages": ("next_page", "previous_page"),
    "Timer": ("timer_toggle", "timer_pause", "timer_resume", "timer_reset",
              "timer_more_minutes", "timer_fewer_minutes"),
}


@dataclass
class Page:
    """One screen's worth of widgets. The dashboard shows one page at a time."""

    name: str  # shown in the editor; must be unique and not empty
    widgets: list[WidgetConfig] = field(default_factory=list)
    hotkey: str = ""  # optional shortcut that jumps straight to this page

    def boxes(self) -> dict[str, layout.Box]:
        """The rectangle of each widget of the page, by widget id."""
        return {widget.id: widget.box() for widget in self.widgets}

    def check(self) -> None:
        """Raise ValueError if the widgets are invalid (ids, options, layout).

        The messages are meant for the user (they end up in the editor's dialog or
        on the command line), so they name the widget and the problem. Widget ids
        only need to be unique within their page: each page has its own layout.
        """
        seen = set()
        for widget in self.widgets:
            if not ID_PATTERN.match(widget.id):
                raise ValueError(f"invalid identifier: {widget.id!r} "
                                 "(lowercase letters, digits and _, starting with a letter)")
            if widget.id in seen:
                raise ValueError(f"duplicate identifier: {widget.id!r}")
            seen.add(widget.id)
            _check_options(widget)
        # Layout checks come last: they only make sense once ids are unique, since
        # the boxes are indexed by id.
        boxes = self.boxes()
        for name, box in boxes.items():
            if not box.inside_screen():
                raise ValueError(f"layout: {name!r} is outside the screen")
        pairs = layout.overlaps(boxes)
        if pairs:
            raise ValueError("layout: widgets overlap: "
                             + ", ".join(f"{a} and {b}" for a, b in pairs))


def default_pages() -> list[Page]:
    """The pages of a new configuration: a single page with the default widgets."""
    return [Page("Main", default_widgets())]


@dataclass
class Config:
    """The whole configuration: the palette, the pages and the keyboard shortcuts.

    A plain dataclass, so that two configurations can be compared with == (the
    tests use it to check that saving then loading changes nothing) and copied
    cheaply. It holds no behaviour besides validation.
    """

    colors: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COLORS))
    pages: list[Page] = field(default_factory=default_pages)
    # Action name (a key of HOTKEY_ACTIONS) -> shortcut text; empty means none.
    hotkeys: dict[str, str] = field(default_factory=lambda: dict(HOTKEY_ACTIONS))
    # The browser's part: displays, feeds, places and layouts (see web_settings.py).
    web: dict = field(default_factory=web_settings.copy_default)

    def check(self) -> None:
        """Raise ValueError if the pages or the shortcuts are invalid."""
        if not self.pages:
            raise ValueError("there must be at least one page")
        names = set()
        for page in self.pages:
            if not page.name.strip():
                raise ValueError("a page has no name")
            if page.name in names:
                raise ValueError(f"two pages are called {page.name!r}")
            names.add(page.name)
            try:
                page.check()
            except ValueError as error:
                # With several pages, say which one the problem is in.
                raise ValueError(f"page {page.name!r}: {error}" if len(self.pages) > 1
                                 else str(error)) from None
        # Shortcuts last: they refer to pages by name, which are valid by now.
        self._check_hotkeys()
        # The browser's section is checked by the same function that accepts it from the API.
        web_settings.check(self.web)

    def _check_hotkeys(self) -> None:
        """Raise ValueError for an invalid shortcut, or one used for two things."""
        used: dict[str, str] = {}  # canonical shortcut -> what it does
        shortcuts = [(text, action) for action, text in self.hotkeys.items()]
        shortcuts += [(page.hotkey, f"page {page.name!r}") for page in self.pages]
        for text, purpose in shortcuts:
            if not text.strip():
                continue  # no shortcut: perfectly valid
            # Compare canonical forms: "Ctrl+X" and "x+ctrl" are the same key press,
            # and Windows would refuse to register the second one.
            canonical = hotkeys.normalize(text)  # ValueError if it is not a shortcut
            if canonical in used:
                raise ValueError(f"shortcut {text!r} is used for both {used[canonical]} "
                                 f"and {purpose}")
            used[canonical] = purpose


# The configuration loaded by load(), shared by the modules that need it at import
# time (the palette). A module-level variable is the simplest thing that works for
# a program that loads its configuration once.
_current: Config | None = None


def current() -> Config:
    """The loaded configuration (the default file, if load() was not called)."""
    return _current if _current is not None else load(None)


def load(path: str | Path | None, validate: bool = True) -> Config:
    """Read the configuration file and make it the current one.

    A file with the .xml suffix is read in the previous format, any other as JSON. A
    missing default file gives the default settings; a missing file given explicitly
    is an error. With validate=False the file is only read, not checked (overlapping
    widgets, shortcuts used twice...) and not made the current configuration: the
    editor uses it to open a file that needs fixing.
    """
    global _current
    # Start from the defaults: whatever the file does not say keeps its default.
    config = Config()
    file = Path(path) if path else default_path()
    if file.exists():
        try:
            if file.suffix == ".xml":
                _apply(config, ET.parse(file).getroot())
            else:
                _apply_json(config, _read_json(file))
            if validate:
                config.check()
        except ET.ParseError as error:
            raise ConfigError(f"{file}: invalid XML ({error})") from error
        except ValueError as error:
            # Name the file, so that the message makes sense far from the editor.
            raise ConfigError(f"{file}: {error}") from error
    elif path:
        # The user asked for this very file: silently using the defaults instead
        # would hide a typo in the path.
        raise ConfigError(f"Configuration file not found: {file}")
    if validate:
        _current = config
    return config


def save(config: Config, path: str | Path | None = None) -> None:
    """Write the configuration as JSON, to the default file without a path.

    A path with the .xml suffix is not written in XML any more: the JSON file beside
    it is written instead, so that a single format is ever on disk. Comments in an
    existing file are not kept.
    """
    target = Path(path) if path else default_path()
    if target.suffix == ".xml":
        target = target.with_suffix(".json")
    target.write_text(json.dumps(_to_json(config), indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")


def migrate(path: str | Path | None = None) -> Path:
    """Convert a previous XML configuration to the JSON file beside it; return that file.

    Without a path, the owner's XML file is converted, else the shared one. The source
    is checked before anything is written, and an existing JSON file is never
    overwritten: converting twice must not lose changes made since.
    """
    if path:
        source = Path(path)
    else:
        source = next((candidate for candidate in (LEGACY_LOCAL_PATH, LEGACY_DEFAULT_PATH)
                       if candidate.exists()), None)
        if source is None:
            raise ConfigError("no previous XML configuration to convert")
    target = source.with_suffix(".json")
    if target.exists():
        raise ConfigError(f"{target} already exists: nothing was converted")
    config = load(source, validate=False)
    try:
        config.check()
    except ValueError as error:
        raise ConfigError(f"{source}: {error}") from error
    save(config, target)
    return target


# --- JSON -----------------------------------------------------------------


def to_document(config: Config) -> dict:
    """The configuration as the JSON document that the file and the API both use."""
    return _to_json(config)


def parse_document(data: dict) -> Config:
    """The configuration a JSON document describes; ValueError if it is not valid.

    The result is checked like a loaded file, so that nothing invalid can be saved
    through the API. Nothing is written and the current configuration is not changed.
    """
    result = Config()
    _apply_json(result, data)
    result.check()
    return result


def _to_json(config: Config) -> dict:
    """The configuration as a JSON document: plain dictionaries, lists and values."""
    # Every option is written, even the default ones: the file then documents what can
    # be set, and changing a default later will not alter saved files.
    return {
        "version": FORMAT_VERSION,
        "colors": {name: config.colors[name] for name in DEFAULT_COLORS},
        "hotkeys": {action: config.hotkeys.get(action, "") for action in HOTKEY_ACTIONS},
        "web": web_settings.check(config.web),
        "pages": [
            {
                "name": page.name,
                "hotkey": page.hotkey,
                "widgets": [
                    {"id": widget.id, "type": widget.type, "x": widget.x, "y": widget.y,
                     "options": {option.name: widget.options[option.name]
                                 for option in catalog.TYPES[widget.type].options}}
                    for widget in page.widgets
                ],
            }
            for page in config.pages
        ],
    }


def _read_json(file: Path) -> dict:
    """The JSON object of a file; ValueError if it is not valid JSON or not an object."""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON ({error})") from error
    if not isinstance(data, dict):
        raise ValueError("the file must hold a JSON object")
    return data


def _apply_json(config: Config, data: dict) -> None:
    """Fill a Config from a JSON document; raises ValueError on a bad value."""
    version = data.get("version", FORMAT_VERSION)
    if version != FORMAT_VERSION:
        raise ValueError(f"unknown format version {version!r} (expected {FORMAT_VERSION})")
    # Colours first, as in the XML reader: a mistake in the shortest section is reported
    # first.
    for name, value in _object(data, "colors").items():
        if name not in DEFAULT_COLORS:
            raise ValueError(f"unknown colour: {name!r} (valid: {', '.join(DEFAULT_COLORS)})")
        config.colors[name] = _colour(name, _text(value, f"colour {name!r}"))
    for action, value in _object(data, "hotkeys").items():
        if action not in HOTKEY_ACTIONS:
            raise ValueError(f"unknown shortcut action {action!r} "
                             f"(valid: {', '.join(HOTKEY_ACTIONS)})")
        config.hotkeys[action] = _text(value, f"shortcut {action!r}").strip()
    # No "pages" key: the default page stays (see Config).
    if "pages" in data:
        if not isinstance(data["pages"], list):
            raise ValueError("pages must be a list")
        config.pages = [_page_from_json(item) for item in data["pages"]]
    # The browser's section is optional: without it, nothing is configured for the browser.
    if "web" in data:
        config.web = web_settings.check(data["web"])


def _object(data: dict, key: str) -> dict:
    """The dictionary under `key` (empty when absent); ValueError for any other type."""
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return value


def _text(value, what: str) -> str:
    """A text value (a number is accepted and written as text); ValueError otherwise."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"{what}: expected text")
    return str(value)


def _page_from_json(item) -> Page:
    """One page of the JSON document."""
    if not isinstance(item, dict):
        raise ValueError("each page must be an object")
    widgets = item.get("widgets", [])
    if not isinstance(widgets, list):
        raise ValueError(f"page {item.get('name', '')!r}: widgets must be a list")
    return Page(_text(item.get("name", ""), "page name"),
                [_widget_from_json(widget) for widget in widgets],
                _text(item.get("hotkey", ""), "page shortcut").strip())


def _widget_from_json(item) -> WidgetConfig:
    """One widget of the JSON document, with the same rules as the XML reader."""
    if not isinstance(item, dict):
        raise ValueError("each widget must be an object")
    name = _text(item.get("id", ""), "widget identifier")
    kind = _text(item.get("type", ""), f"widget {name!r}, type")
    if kind not in catalog.TYPES:
        raise ValueError(f"widget {name!r}: unknown type {kind!r} "
                         f"(valid: {', '.join(catalog.TYPES)})")
    x, y = item.get("x"), item.get("y")
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in (x, y)):
        raise ValueError(f"widget {name!r}: x and y must be integers")
    schema = {option.name: option for option in catalog.TYPES[kind].options}
    options = {}
    for option_name, value in _object(item, "options").items():
        option = schema.get(option_name)
        if option is None:
            # Refused rather than ignored, as in the XML reader: a typo would otherwise
            # have no effect and no explanation.
            raise ValueError(f"widget {name!r}: unknown option {option_name!r} "
                             f"(valid: {', '.join(schema) or 'none'})")
        if option.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"widget {name!r}, option {option_name!r}: "
                                 "expected true or false")
            options[option_name] = value
        else:
            options[option_name] = _text(value, f"widget {name!r}, option {option_name!r}")
    return WidgetConfig(name, kind, x, y, options)


def _colour(name: str, value: str) -> str:
    """Check that Pillow understands a colour; returns it unchanged."""
    try:
        # Only to validate: the colour is stored as written, and Pillow will parse it
        # again when drawing.
        ImageColor.getrgb(value)
    except ValueError as error:
        raise ValueError(f"invalid colour {name!r}: {value!r}") from error
    return value


def main(argv: list[str] | None = None) -> int:
    """Command line: `migrate` converts a previous XML configuration to JSON, once."""
    parser = argparse.ArgumentParser(description="Configuration tools.")
    commands = parser.add_subparsers(dest="command", required=True)
    convert = commands.add_parser("migrate", help="convert a previous XML file to JSON")
    convert.add_argument("file", nargs="?",
                         help="XML file (default: config.local.xml, else config.xml)")
    args = parser.parse_args(argv)
    target = migrate(args.file)
    print(f"written: {target}")
    return 0


# --- Reading --------------------------------------------------------------


def _apply(config: Config, root: ET.Element) -> None:
    """Fill a Config from the XML root; raises ValueError on a bad value."""
    # Colours first: they are independent of the widgets, and a mistake in them is
    # reported before one in the (longer) list of widgets.
    for item in root.findall("colors/color"):
        name, value = item.get("name", ""), (item.text or "").strip()
        if name not in DEFAULT_COLORS:
            raise ValueError(f"unknown colour: {name!r} "
                             f"(valid: {', '.join(DEFAULT_COLORS)})")
        config.colors[name] = _colour(name, value)

    pages = root.find("pages")
    widgets = root.find("widgets")
    if pages is not None:
        config.pages = [_read_page(item) for item in pages.findall("page")]
    # A <widgets> element at the top level is the format from before pages existed:
    # it is a single page.
    elif widgets is not None:
        config.pages = [Page("Main", [_read_widget(item) for item in widgets.findall("widget")])]
    # Neither: either an empty file (the default widgets stay) or a file in the
    # oldest format, recognised by one of its old sections.
    elif root.find("fields") is not None or root.find("layout") is not None \
            or root.find("city") is not None or root.find("timezone") is not None:
        _apply_legacy(config, root)

    for item in root.findall("hotkeys/hotkey"):
        action = item.get("action", "")
        if action not in HOTKEY_ACTIONS:
            raise ValueError(f"unknown shortcut action {action!r} "
                             f"(valid: {', '.join(HOTKEY_ACTIONS)})")
        config.hotkeys[action] = (item.text or "").strip()


def _read_page(item: ET.Element) -> Page:
    """Read one <page> element and its widgets."""
    return Page(item.get("name", ""), [_read_widget(widget) for widget in item.findall("widget")],
                item.get("hotkey", "").strip())


def _read_widget(item: ET.Element) -> WidgetConfig:
    """Read one <widget> element."""
    # Missing attributes read as empty strings, which the checks below then reject
    # with a clear message instead of a KeyError.
    name, kind = item.get("id", ""), item.get("type", "")
    if kind not in catalog.TYPES:
        raise ValueError(f"widget {name!r}: unknown type {kind!r} "
                         f"(valid: {', '.join(catalog.TYPES)})")
    try:
        x, y = int(item.get("x", "")), int(item.get("y", ""))
    except ValueError:
        raise ValueError(f"widget {name!r}: x and y must be integers") from None
    options = {}
    schema = {option.name: option for option in catalog.TYPES[kind].options}
    for element in item.findall("option"):
        option = schema.get(element.get("name", ""))
        if option is None:
            # An unknown option is most likely a typo: refuse rather than ignore it,
            # or the user would wonder why the setting has no effect.
            raise ValueError(f"widget {name!r}: unknown option {element.get('name')!r} "
                             f"(valid: {', '.join(schema) or 'none'})")
        text = (element.text or "").strip()
        options[option.name] = _boolean(text, name, option.name) if option.kind == "bool" else text
    return WidgetConfig(name, kind, x, y, options)


def _check_options(widget: WidgetConfig) -> None:
    """Raise ValueError if the options of a widget have values that cannot work."""
    for option in catalog.TYPES[widget.type].options:
        value = widget.options[option.name]
        if option.kind == "timezone":
            try:
                ZoneInfo(str(value))
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError(f"widget {widget.id!r}: unknown time zone: "
                                 f"{value!r}") from None
        # The two checks below are generic: they read their rules from the catalog, so a
        # new "choice" or "int" option needs no code here, only an entry in catalog.py.
        elif option.kind == "choice" and value not in option.choices:
            raise ValueError(f"widget {widget.id!r}, option {option.name!r}: {value!r} is not "
                             f"one of {', '.join(option.choices)}")
        elif option.kind == "int":
            # Kept as text in the file and in the editor's spin box: check it reads
            # as a whole number within the range the catalog allows.
            try:
                number = int(str(value).strip())
            except ValueError:
                raise ValueError(f"widget {widget.id!r}, option {option.name!r}: "
                                 f"{value!r} is not a whole number") from None
            if not option.minimum <= number <= option.maximum:
                raise ValueError(f"widget {widget.id!r}, option {option.name!r}: {number} is "
                                 f"not between {option.minimum} and {option.maximum}")
    # The rules below are specific to one kind of widget. They live here rather
    # than in the widget classes so that the editor can apply them without
    # importing the widgets (and, with them, the Windows hardware readers).
    if widget.type in ("weather", "forecast"):
        city = str(widget.options["city"]).strip()
        latitude = str(widget.options["latitude"]).strip()
        longitude = str(widget.options["longitude"]).strip()
        if not city:
            raise ValueError(f"widget {widget.id!r}: the city is empty")
        # Both or neither: without coordinates the city is looked up by name, but
        # half a position is a mistake.
        if bool(latitude) != bool(longitude):
            raise ValueError(f"widget {widget.id!r}: latitude and longitude go together")
        try:
            # Accept a decimal comma, as typed on a French keyboard.
            numbers = [float(value.replace(",", ".")) for value in (latitude, longitude) if value]
        except ValueError:
            raise ValueError(f"widget {widget.id!r}: invalid latitude or longitude") from None
        if numbers and not (-90 <= numbers[0] <= 90 and -180 <= numbers[1] <= 180):
            raise ValueError(f"widget {widget.id!r}: latitude or longitude out of range")
    # A news feed is downloaded: only web addresses, never a local file.
    if widget.type == "rss":
        try:
            web.check_url(str(widget.options["url"]).strip())
        except ValueError as error:
            raise ValueError(f"widget {widget.id!r}: {error}") from None
    # A drive letter, with or without the colon and the backslash: C, C:, C:\
    if widget.type == "disk" and not re.fullmatch(r"[A-Za-z]:?\\?", str(widget.options["drive"]).strip()):
        raise ValueError(f"widget {widget.id!r}: invalid drive "
                         f"{widget.options['drive']!r} (for example C:)")


def _boolean(text: str, widget: str, option: str) -> bool:
    """Read "true" or "false" (any case); anything else is an error."""
    value = text.strip().lower()
    if value not in ("true", "false"):
        raise ValueError(f"widget {widget!r}, option {option!r}: expected true or false")
    return value == "true"


# --- Previous format --------------------------------------------------------
#
# Before widgets could be added and removed, the file had one global city and
# time zone, a list of fields to show or hide, and the position of each panel.
# Such files are converted on the fly (never rewritten), so that users keep their
# settings after an upgrade.

# Sub-fields of the previous format -> (widget id, option name).
_LEGACY_OPTIONS = {
    "clock.date": ("clock", "show_date"),
    "weather.details": ("weather", "show_details"),
    "cpu.frequency": ("cpu", "show_frequency"),
    "cpu.temperature": ("cpu", "show_temperature"),
    "cpu.threads": ("cpu", "show_threads"),
    "gpu.frequency": ("gpu", "show_frequency"),
    "gpu.temperature": ("gpu", "show_temperature"),
    "gpu.fps": ("gpu", "show_fps"),
    "audio.output": ("audio", "show_output"),
    "audio.input": ("audio", "show_input"),
}


def _apply_legacy(config: Config, root: ET.Element) -> None:
    """Convert <city>, <timezone>, <fields> and <layout> to the default widgets."""
    # In the previous format the panels were fixed: their ids are the kinds' names,
    # which are also the ids of the default widgets.
    widgets = config.pages[0].widgets
    by_id = {widget.id: widget for widget in widgets}
    city = root.find("city")
    if city is not None and "weather" in by_id:
        options = by_id["weather"].options
        options["city"] = city.get("name", options["city"])
        # Coordinates left out meant "look the city up": do not keep the default city's.
        options["latitude"] = city.get("latitude", "")
        options["longitude"] = city.get("longitude", "")
    timezone = (root.findtext("timezone") or "").strip()
    if timezone and "clock" in by_id:
        by_id["clock"].options["timezone"] = timezone
    for item in root.findall("layout/panel"):
        widget = by_id.get(item.get("name", ""))
        if widget is not None:
            try:
                widget.x, widget.y = int(item.get("x", "")), int(item.get("y", ""))
            except ValueError:
                raise ValueError(f"panel {widget.id!r}: x and y must be integers") \
                    from None
    hidden = set()
    for item in root.findall("fields/field"):
        name = item.get("name", "")
        enabled = _boolean(item.get("enabled", "true"), name, "enabled")
        if name in by_id:  # a whole panel
            # A hidden panel is a widget that does not exist any more.
            if not enabled:
                hidden.add(name)
        elif name in _LEGACY_OPTIONS:
            widget_id, option = _LEGACY_OPTIONS[name]
            by_id[widget_id].options[option] = enabled
        else:
            raise ValueError(f"unknown field: {name!r}")
    config.pages[0].widgets = [widget for widget in widgets if widget.id not in hidden]


if __name__ == "__main__":
    sys.exit(main())
