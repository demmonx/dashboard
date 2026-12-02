"""Start the dashboard at login on Linux: an XDG autostart entry.

    python -m usb_dashboard.autostart install     # create the autostart entry
    python -m usb_dashboard.autostart status      # is it there? what does it say?
    python -m usb_dashboard.autostart uninstall   # remove it

This is the Linux implementation of the "autostart" part (see platform_support.py);
the command line above is the same on both systems, and autostart.main hands over
here on Linux. The entry is a .desktop file in ~/.config/autostart (or
$XDG_CONFIG_HOME/autostart): GNOME and KDE both start every such file at login, so
one file serves both desktops. It starts the daemon with `--wait` (the screen may
be absent at login) and `--log` (no terminal at login), from the project folder.

Nothing is installed with root rights, and nothing is started now: the entry only
applies at the next login. The log goes to $XDG_STATE_HOME/usb-dashboard/daemon.log
(by default ~/.local/state/usb-dashboard/daemon.log), the place the XDG standard
gives to state such as logs.

Not verified on a real Linux desktop: the tests check the file's content and where
it is written, with a temporary home folder.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ENTRY_NAME = "usb-dashboard.desktop"
# The project folder: the one that contains the usb_dashboard package. The entry starts
# there, so that `python -m usb_dashboard.daemon` finds the package and config.json.
PROJECT_DIR = Path(__file__).resolve().parent.parent
# Words that need no quoting in a .desktop Exec line.
SAFE_ARGUMENT = re.compile(r"[A-Za-z0-9_./=:,+-]+")


def config_home() -> Path:
    """The XDG configuration folder: $XDG_CONFIG_HOME, or ~/.config."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def state_home() -> Path:
    """The XDG state folder: $XDG_STATE_HOME, or ~/.local/state."""
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")


def default_log_path() -> Path:
    """Where the start-up daemon writes its messages: the XDG state folder of the program."""
    return state_home() / "usb-dashboard" / "daemon.log"


def entry_path() -> Path:
    """The autostart entry's file: <config folder>/autostart/usb-dashboard.desktop."""
    return config_home() / "autostart" / ENTRY_NAME


def quote(argument: str) -> str:
    """One argument of a .desktop Exec line, quoted when it needs it.

    The desktop standard reads "%" as a field code and "$", "`", "\\" and '"' as special
    inside quotes, so they are escaped: "%" is doubled, the others get a backslash.
    """
    if SAFE_ARGUMENT.fullmatch(argument):
        return argument
    escaped = re.sub(r'(["`$\\])', r"\\\1", argument).replace("%", "%%")
    return f'"{escaped}"'


def exec_line(python: str, extra: list[str], log: Path) -> str:
    """The Exec line: the daemon with --wait, its log file and the extra arguments."""
    arguments = ["-m", "usb_dashboard.daemon", "--wait", "--log", str(log), *extra]
    return " ".join(quote(part) for part in [python, *arguments])


def desktop_entry(python: str, extra: list[str], log: Path, project: Path) -> str:
    """The text of the .desktop file that starts the daemon at login."""
    # X-GNOME-Autostart-enabled is the key GNOME reads to decide whether to start the
    # entry; KDE reads the standard entry itself. Both are set so that neither ignores it.
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=USB Dashboard",
        "Comment=Starts the USB screen dashboard at login",
        f"Exec={exec_line(python, extra, log)}",
        f"Path={project}",
        "Terminal=false",
        "X-GNOME-Autostart-enabled=true",
        "",
    ])


def install(extra: list[str] | None = None) -> Path:
    """Write (or replace) the autostart entry; return its path.

    The log folder is created first: the daemon opens its log file but does not make
    the folders for it.
    """
    log = default_log_path()
    log.parent.mkdir(parents=True, exist_ok=True)
    path = entry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(desktop_entry(sys.executable, extra or [], log, PROJECT_DIR),
                    encoding="utf-8")
    return path


def uninstall() -> bool:
    """Remove the autostart entry; False if there was none."""
    path = entry_path()
    if not path.exists():
        return False
    path.unlink()
    return True


def status() -> str | None:
    """The entry's text, or None when it is not there."""
    path = entry_path()
    return path.read_text(encoding="utf-8") if path.exists() else None


def main(argv: list[str] | None = None) -> int:
    """The command line: install, uninstall or status. Returns the exit status."""
    parser = argparse.ArgumentParser(description="Start the dashboard when you log in.")
    parser.add_argument("action", choices=("install", "uninstall", "status"))
    # Whatever follows is for the daemon (for example --brightness 80), as on Windows.
    parser.add_argument("daemon_args", nargs=argparse.REMAINDER,
                        help="extra arguments for the daemon (install only)")
    args = parser.parse_args(argv)
    if args.action == "install":
        try:
            path = install(args.daemon_args)
        except OSError as error:
            print(f"Could not write the autostart entry: {error}", file=sys.stderr)
            return 1
        print(f"Wrote {path}: the dashboard starts at your next login.")
        print(f"Messages are written to {default_log_path()}")
        return 0
    if args.action == "uninstall":
        print("Removed." if uninstall() else "There was no autostart entry.")
        return 0
    text = status()
    print(f"{entry_path()}\n{text}" if text is not None else "Not registered.")
    return 0 if text is not None else 1
