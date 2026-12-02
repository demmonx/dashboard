"""What the dashboard shows: one module per kind of widget.

To add a kind, create a module with a Widget subclass, list it in CLASSES here
and describe it (size, options) in catalog.py.

Importing this package imports every widget module, and with them the metrics client
and the palette. Widgets never read the hardware: they ask the metrics service (see
metrics_api.py). The palette reads the configuration when it is imported, so this
package must be imported after config.load() has run: see daemon.main().
"""

from __future__ import annotations

from usb_dashboard.config import WidgetConfig

from .audio import Audio
from .base import Widget
from .clock import Clock
from .cpu import Cpu
from .disk import Disk
from .forecast import Forecast
from .gpu import Gpu
from .graph import Graph
from .network import Network
from .processes import Processes
from .ram import Ram
from .rss import Rss
from .timer import Timer
from .weather import Weather

# Kind name -> class. Built from the classes' own `type` attribute, so that a name
# is written once (in the class) and cannot drift from the mapping.
# Adding a kind of widget means one line here (and one entry in catalog.py): the
# daemon, the editor and the configuration all find it through these two tables.
CLASSES: dict[str, type[Widget]] = {
    widget.type: widget for widget in (Clock, Weather, Cpu, Gpu, Ram, Disk, Network, Audio,
                                       Graph, Processes, Timer, Forecast, Rss)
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
