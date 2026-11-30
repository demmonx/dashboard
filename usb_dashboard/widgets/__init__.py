"""What the dashboard shows: one module per kind of widget.

To add a kind, create a module with a Widget subclass, list it in CLASSES here
and describe it (size, options) in catalog.py.

Importing this package imports every widget module, and with them the hardware
readers (sensors.py) and the palette. The palette reads the configuration when it
is imported, so this package must be imported after config.load() has run: see
daemon.main().
"""

from __future__ import annotations

from usb_dashboard.config import WidgetConfig

from .audio import Audio
from .base import Widget
from .clock import Clock
from .cpu import Cpu
from .disk import Disk
from .gpu import Gpu
from .network import Network
from .ram import Ram
from .weather import Weather

# Kind name -> class. Built from the classes' own `type` attribute, so that a name
# is written once (in the class) and cannot drift from the mapping.
CLASSES: dict[str, type[Widget]] = {
    widget.type: widget for widget in (Clock, Weather, Cpu, Gpu, Ram, Disk, Network, Audio)
}


# A factory function rather than constructors called by the daemon: the daemon
# only knows configuration entries, and this is the one place that maps a kind's
# name to its class and passes the position on.
def create(widget: WidgetConfig) -> Widget:
    """Make the widget described by a configuration entry."""
    # A copy of the options: two widgets must never share (and change) one dict.
    instance = CLASSES[widget.type](dict(widget.options))
    instance.id = widget.id
    instance.position = (widget.x, widget.y)
    return instance


__all__ = ["CLASSES", "Widget", "create"]
