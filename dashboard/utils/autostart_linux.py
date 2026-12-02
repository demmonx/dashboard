"""Start a dashboard service at login on Linux: an XDG autostart entry, one per service.

This is the Linux implementation of the start-up part; autostart.main hands over here on Linux.
The entry is a .desktop file in ~/.config/autostart (or $XDG_CONFIG_HOME/autostart): GNOME and
KDE both start every such file at login, so one file serves both desktops. It starts the
service from the project folder, with `--log` (no terminal at login), and the USB screen's
entry also with `--wait` (the screen may be absent at login).

Nothing is installed with root rights, and nothing is started now: the entry only applies at
the next login. The logs go to $XDG_STATE_HOME/dashboard (by default ~/.local/state/dashboard),
the place the XDG standard gives to state such as logs.

Not verified on a real Linux desktop: the tests check the file's content and where it is
written, with a temporary home folder.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from dashboard.utils.service import USB, Service

# The project folder: the one that contains the dashboard package (this file is in
# dashboard/utils/). The entry starts there, so that `python -m ...` finds the package and
# config.json.
PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
# Words that need no quoting in a .desktop Exec line.
SAFE_ARGUMENT = re.compile(r"[A-Za-z0-9_./=:,+-]+")
# The USB screen's entry name, kept for the existing callers and their tests.
ENTRY_NAME = USB.entry


def config_home() -> Path:
    """The XDG configuration folder: $XDG_CONFIG_HOME, or ~/.config."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def state_home() -> Path:
    """The XDG state folder: $XDG_STATE_HOME, or ~/.local/state."""
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")


def default_log_path(service: Service = USB) -> Path:
    """Where the service writes its messages: the XDG state folder of the program."""
    return state_home() / "dashboard" / service.log_name


def entry_path(service: Service = USB) -> Path:
    """The autostart entry's file: <config folder>/autostart/<entry name>."""
    return config_home() / "autostart" / service.entry


def quote(argument: str) -> str:
    """One argument of a .desktop Exec line, quoted when it needs it.

    The desktop standard reads "%" as a field code and "$", "`", "\\" and '"' as special inside
    quotes, so they are escaped: "%" is doubled, the others get a backslash.
    """
    if SAFE_ARGUMENT.fullmatch(argument):
        return argument
    escaped = re.sub(r'(["`$\\])', r"\\\1", argument).replace("%", "%%")
    return f'"{escaped}"'


def exec_line(python: str, extra: list[str], log: Path, service: Service = USB) -> str:
    """The Exec line: the program with its arguments, its log file and the extra arguments."""
    arguments = ["-m", service.module, *service.arguments, "--log", str(log), *extra]
    return " ".join(quote(part) for part in [python, *arguments])


def desktop_entry(python: str, extra: list[str], log: Path, project: Path,
                  service: Service = USB) -> str:
    """The text of the .desktop file that starts the service at login."""
    # X-GNOME-Autostart-enabled is the key GNOME reads to decide whether to start the entry; KDE
    # reads the standard entry itself. Both are set so that neither ignores it.
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        f"Name={service.task}",
        f"Comment={service.description} at login",
        f"Exec={exec_line(python, extra, log, service)}",
        f"Path={project}",
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
        "",
    ])


def install(extra: list[str] | None = None, service: Service = USB) -> Path:
    """Write (or replace) the service's autostart entry; return its path.

    The log folder is created first: the program opens its log file but does not make the
    folders for it.
    """
    log = default_log_path(service)
    log.parent.mkdir(parents=True, exist_ok=True)
    path = entry_path(service)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(desktop_entry(sys.executable, extra or [], log, PROJECT_DIR, service),
                    encoding="utf-8")
    return path


def uninstall(service: Service = USB) -> bool:
    """Remove the service's autostart entry; False if there was none."""
    path = entry_path(service)
    if not path.exists():
        return False
    path.unlink()
    return True


def status(service: Service = USB) -> str | None:
    """The entry's text, or None when it is not there."""
    path = entry_path(service)
    return path.read_text(encoding="utf-8") if path.exists() else None


def main(argv: list[str] | None = None, service: Service = USB) -> int:
    """The command line: install, uninstall or status. Returns the exit status."""
    parser = argparse.ArgumentParser(description=f"{service.description} when you log in.")
    parser.add_argument("action", choices=("install", "uninstall", "status"))
    # Whatever follows is for the program (for example --brightness 80), as on Windows.
    parser.add_argument("daemon_args", nargs=argparse.REMAINDER,
                        help="extra arguments for the program (install only)")
    args = parser.parse_args(argv)
    if args.action == "install":
        try:
            path = install(args.daemon_args, service)
        except OSError as error:
            print(f"Could not write the autostart entry: {error}", file=sys.stderr)
            return 1
        print(f"Wrote {path}: it starts at your next login.")
        print(f"Messages are written to {default_log_path(service)}")
        return 0
    if args.action == "uninstall":
        print("Removed." if uninstall(service) else "There was no autostart entry.")
        return 0
    text = status(service)
    print(f"{entry_path(service)}\n{text}" if text is not None else "Not registered.")
    return 0 if text is not None else 1
