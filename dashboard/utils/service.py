"""The programs the dashboard runs as services, each started at login by its own task.

There are two: the USB screen (the daemon, which draws the pages on the small screen) and the
API (the collector and the server, which the daemon and the web interface read). Each has its
own start-up entry, its own log file, and its own command line, so one can be installed,
stopped or removed without the other.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Service:
    """One program started at login: how it is named, what it runs, where it logs."""

    task: str  # the Windows task's name, as shown to the user
    description: str  # what the task does, for the task's own description
    module: str  # the module run with python -m
    log_name: str  # the file in the local data folder (dashboard/<log_name>)
    entry: str  # the Linux autostart file's name
    arguments: tuple[str, ...] = ()  # always given to the program, before the user's own
    # Seconds after logon before the task starts (an ISO 8601 duration, as Task Scheduler wants):
    # the API starts first, the USB screen after it, since the daemon reads the API.
    delay: str = "PT15S"


USB = Service(
    task="USB Dashboard",
    description="Starts the USB screen dashboard",
    module="dashboard.usb.daemon",
    log_name="daemon.log",
    entry="dashboard-usb.desktop",
    # --wait: the screen may be absent at logon, or unplugged later; keep retrying.
    arguments=("--wait",),
    delay="PT25S",
)

API = Service(
    task="Dashboard API",
    description="Starts the dashboard's web API",
    module="dashboard.api.metrics_api",
    log_name="api.log",
    entry="dashboard-api.desktop",
    # Listens on the local network, so that phones and tablets can pair (see the README).
    arguments=("--lan",),
    delay="PT10S",
)
