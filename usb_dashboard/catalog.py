"""The kinds of widgets the dashboard can show: names, sizes, options.

Pure data, with no dependency on the rest of the project, so that the
configuration, the widgets and the editor can all use it. The code that draws
each kind of widget is in widgets/.

The dashboard shows any number of widgets, each one an instance of a kind (two
clocks with different time zones, for example). Its instances, their positions
and their option values are in the configuration.

Why a catalog: the editor needs to know what can be added and which options each
kind has, without importing the widgets themselves (which load Windows hardware
libraries). Describing the kinds as data lets the editor build its forms
generically, and lets the configuration validate a file without any drawing code.
Adding a kind means adding an entry here and a class in widgets/.
"""

from __future__ import annotations

from dataclasses import dataclass

WIDTH, HEIGHT = 480, 320  # the screen, in landscape


@dataclass(frozen=True)
class Option:
    """A setting of a kind of widget.

    ``kind`` is one of:

    - "bool": a check box; ``default`` is a bool;
    - "text": a free text field;
    - "timezone": a list of IANA time zones;
    - "choice": one value among ``choices`` (a drop-down list in the editor);
    - "int": a whole number between ``minimum`` and ``maximum`` (a spin box).

    Every kind but "bool" keeps its value as a string, as written in the file; the
    widgets convert numbers themselves. The configuration checks the values
    against these rules before anything is drawn or saved.
    """

    name: str  # the key in the configuration file and in widget.options
    label: str  # what the editor shows
    kind: str
    default: bool | str
    choices: tuple[str, ...] = ()  # the allowed values of a "choice" option
    minimum: int = 0  # the range of an "int" option
    maximum: int = 0


@dataclass(frozen=True)
class WidgetType:
    """A kind of widget: how it is called, how big it is, what can be set."""

    name: str  # the value of `type` in the configuration file
    label: str  # what the editor shows
    size: tuple[int, int]  # width and height on the screen, fixed
    options: tuple[Option, ...] = ()


# The sizes below are the ones of the original fixed layout, so that the default
# configuration looks the same as it always did: two half-width cards side by
# side (233 px each, with a 5 px gap), full-width cards (471 px) and the header,
# split in two halves of 240 px.
TYPES: dict[str, WidgetType] = {t.name: t for t in (
    WidgetType("clock", "Clock", (240, 48), (
        Option("timezone", "Time zone", "timezone", "UTC"),
        Option("show_date", "Date", "bool", True),
    )),
    WidgetType("weather", "Weather", (240, 48), (
        Option("city", "City", "text", "London"),
        # Text rather than numbers: an empty field means "look the city up".
        Option("latitude", "Latitude", "text", "51.5074"),
        Option("longitude", "Longitude", "text", "-0.1278"),
        Option("show_details", "Humidity and wind", "bool", True),
    )),
    WidgetType("cpu", "Processor", (233, 97), (
        Option("show_frequency", "Frequency", "bool", True),
        Option("show_temperature", "Temperature", "bool", True),
        Option("show_threads", "Thread count", "bool", True),
    )),
    WidgetType("gpu", "Graphics card", (233, 97), (
        Option("show_frequency", "Frequency", "bool", True),
        Option("show_temperature", "Temperature", "bool", True),
        Option("show_fan", "Fan speed", "bool", True),
        Option("show_fps", "FPS", "bool", True),
    )),
    WidgetType("ram", "Memory (RAM)", (233, 53)),
    WidgetType("disk", "Disk", (233, 53), (
        Option("drive", "Drive", "text", "C:"),
    )),
    WidgetType("network", "Network", (471, 35)),
    WidgetType("audio", "Audio", (471, 68), (
        Option("show_output", "Output", "bool", True),
        Option("show_input", "Input", "bool", True),
    )),
    # The kinds below have no place in the default layout: they are added from the
    # editor, which finds them room. Their sizes reuse the existing widths so that
    # they line up with the other cards.
    # A graph has the size of a processor card, so that the two can swap places in
    # the editor (equal sizes are what makes a swap possible).
    WidgetType("graph", "History graph", (233, 97), (
        Option("metric", "Value", "choice", "cpu",
               choices=("cpu", "gpu", "ram", "net_down", "net_up")),
        Option("minutes", "Minutes shown", "int", "10", minimum=1, maximum=60),
    )),
    # 117 pixels: the title bar and five rows of 18 pixels. "Rows" stops at 5 for that
    # reason: a sixth would not fit in the card.
    WidgetType("processes", "Top processes", (233, 117), (
        Option("sort_by", "Sort by", "choice", "cpu", choices=("cpu", "memory")),
        Option("count", "Rows", "int", "5", minimum=1, maximum=5),
    )),
    # The timer is driven by keyboard shortcuts (start/pause, pause, resume, reset, more
    # and fewer minutes), set in the editor's Shortcuts tab (see config.HOTKEY_ACTIONS),
    # not by options of the widget itself: a shortcut is global, and acts on every
    # timer, whereas an option belongs to one widget. The "minutes" option below is only
    # the length a new countdown starts with; the shortcuts change it while it runs.
    WidgetType("timer", "Timer", (233, 97), (
        Option("label", "Label", "text", "Timer"),
        Option("mode", "Mode", "choice", "countdown", choices=("countdown", "stopwatch")),
        Option("minutes", "Countdown minutes", "int", "25", minimum=1, maximum=600),
        Option("beep", "Beep when done", "bool", True),
        # How the end sounds: this many beeps, each lasting this many seconds.
        Option("beep_count", "Number of beeps", "int", "3", minimum=1, maximum=10),
        Option("beep_seconds", "Seconds per beep", "int", "2", minimum=1, maximum=10),
    )),
    # Full width: a forecast is a row of columns, and six of them need the room.
    WidgetType("forecast", "Forecast", (471, 68), (
        Option("city", "City", "text", "London"),
        Option("latitude", "Latitude", "text", "51.5074"),
        Option("longitude", "Longitude", "text", "-0.1278"),
        Option("mode", "Forecast", "choice", "hourly", choices=("hourly", "daily")),
        Option("count", "Columns", "int", "6", minimum=2, maximum=8),
    )),
    # Full width too, since headlines are long. 200 pixels leave room for ten lines
    # (see layout.headline_metrics, which shrinks the text as headlines are added).
    WidgetType("rss", "News feed", (471, 200), (
        Option("url", "Feed address", "text", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        # Empty: the feed's own title is shown.
        Option("title", "Title", "text", ""),
        Option("count", "Headlines", "int", "10", minimum=1, maximum=10),
        Option("refresh_minutes", "Refresh (minutes)", "int", "15", minimum=1, maximum=1440),
    )),
)}

# (id, kind, x, y): the widgets of a new configuration. Each one is the only
# instance of its kind, so its id is the kind's name.
DEFAULT_WIDGETS = (
    ("clock", "clock", 0, 0),
    ("weather", "weather", 240, 0),
    ("cpu", "cpu", 5, 52),
    ("gpu", "gpu", 243, 52),
    ("ram", "ram", 5, 153),
    ("disk", "disk", 243, 153),
    ("network", "network", 5, 210),
    ("audio", "audio", 5, 249),
)


def default_options(kind: str) -> dict[str, bool | str]:
    """The default value of each option of a kind, by option name.

    A new dictionary at each call, so that a caller may modify it freely.
    """
    return {option.name: option.default for option in TYPES[kind].options}
