"""Dashboard settings, stored in an XML file (config.xml by default).

    <dashboard>
      <pages>
        <page name="Main" hotkey="ctrl+alt+1">
          <widget id="clock" type="clock" x="0" y="0">
            <option name="timezone">Europe/London</option>
            <option name="show_date">true</option>
          </widget>
          <widget id="paris_weather" type="weather" x="240" y="0">...</widget>
        </page>
        <page name="Games">...</page>
      </pages>
      <hotkeys>
        <hotkey action="next_page">ctrl+alt+right</hotkey>
        <hotkey action="previous_page">ctrl+alt+left</hotkey>
      </hotkeys>
      <colors>
        <color name="accent">#ff6b1a</color>
      </colors>
    </dashboard>

The dashboard has one or more pages, each a full screen of widgets, shown one at a
time. Keyboard shortcuts (global: they work whatever program has the focus) go to
the next or previous page, or straight to a page (its `hotkey` attribute).

Each widget is an instance of a kind (see catalog.py), with an id of your
choice (unique within its page), a position and values for the options of its kind. Add or remove
`<widget>` elements to change what the dashboard shows; the same kind can be
used several times. Everything is optional: a missing option keeps its default
value, and a missing file (or a file without `<widgets>`) gives the default
widgets. Files in the previous format (`<city>`, `<timezone>`, `<fields>`,
`<layout>`) are still read.

load() must be called before the palette module is imported, since colours are
read once, at import. Otherwise the default file is loaded on first use.

Structure of this module:

1. the data classes (WidgetConfig, Config) and their validation (Config.check);
2. load() and save(), the entry points;
3. the XML reading helpers, then the reader of the previous file format.

Validation is separate from parsing on purpose: the graphical editor builds a
Config from its form and calls the same check() before writing, so a file that
the editor saves is always a file that load() accepts.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import ImageColor

from usb_dashboard import catalog
from usb_dashboard import hotkeys
from usb_dashboard import layout
from usb_dashboard import web

# config.xml sits at the root of the project, next to the package, so that it is
# easy to find and edit. It is the shared configuration, committed with the code:
# neutral settings that suit anybody (UTC, London...).
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config.xml"
# config.local.xml, next to it, is the owner's own configuration (their city, time
# zone, layout...). It is ignored by git, so private settings are never published,
# and it takes precedence over config.xml whenever it exists.
LOCAL_PATH = DEFAULT_PATH.with_name("config.local.xml")


def default_path() -> Path:
    """The configuration file used when none is named: the local one if there is one.

    The daemon, the editor and the start-up task all go through this, so they always
    agree on which file is the real one. A path given with --config always wins.
    """
    return LOCAL_PATH if LOCAL_PATH.exists() else DEFAULT_PATH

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

    A missing default file gives the default settings; a missing file given
    explicitly is an error. With validate=False the file is only read, not checked
    (overlapping widgets, shortcuts used twice...) and not made the current
    configuration: the editor uses it to open a file that needs fixing.
    """
    global _current
    # Start from the defaults: whatever the file does not say keeps its default.
    config = Config()
    file = Path(path) if path else default_path()
    if file.exists():
        try:
            _apply(config, ET.parse(file).getroot())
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
    """Write the configuration to an XML file (the default one without a path).

    Comments in an existing file are not kept.
    """
    # Build the document as a tree, then let ElementTree write it: escaping of
    # special characters (a city called "A&B") is then not our concern.
    root = ET.Element("dashboard")
    root.append(ET.Comment(" Configuration of the dashboard. Everything is optional. "))
    pages = ET.SubElement(root, "pages")
    for page in config.pages:
        page_element = ET.SubElement(pages, "page", name=page.name)
        if page.hotkey:
            page_element.set("hotkey", page.hotkey)
        for widget in page.widgets:
            element = ET.SubElement(page_element, "widget", id=widget.id, type=widget.type,
                                    x=str(widget.x), y=str(widget.y))
            # Write every option, even the default ones: the file then documents what
            # can be set, and changing a default later will not alter saved files.
            for option in catalog.TYPES[widget.type].options:
                value = widget.options[option.name]
                ET.SubElement(element, "option", name=option.name).text = (
                    ("true" if value else "false") if option.kind == "bool" else str(value))
    shortcuts = ET.SubElement(root, "hotkeys")
    for action in HOTKEY_ACTIONS:
        ET.SubElement(shortcuts, "hotkey", action=action).text = config.hotkeys.get(action, "")
    colors = ET.SubElement(root, "colors")
    for name in DEFAULT_COLORS:
        ET.SubElement(colors, "color", name=name).text = config.colors[name]
    ET.indent(root)  # readable file, one element per line
    ET.ElementTree(root).write(Path(path) if path else default_path(),
                               encoding="UTF-8", xml_declaration=True)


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
        try:
            # Only to validate: the colour is stored as written, and Pillow will
            # parse it again when drawing.
            ImageColor.getrgb(value)
        except ValueError as error:
            raise ValueError(f"invalid colour {name!r}: {value!r}") from error
        config.colors[name] = value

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
