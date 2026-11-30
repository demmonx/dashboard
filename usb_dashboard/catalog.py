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

    ``kind`` is "bool" (a check box), "text" (a text field) or "timezone" (a
    list of IANA time zones); ``default`` is a bool for "bool" and a string
    otherwise.
    """

    name: str  # the key in the configuration file and in widget.options
    label: str  # what the editor shows
    kind: str
    default: bool | str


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
