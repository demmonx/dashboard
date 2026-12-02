"""Start the dashboard automatically when you log in to Windows.

    python -m usb_dashboard.autostart install     # register the start-up task
    python -m usb_dashboard.autostart status      # is it registered? what did it last do?
    python -m usb_dashboard.autostart uninstall   # remove it

It registers a Windows scheduled task, run at each logon of the current user, that
starts the daemon (python -m usb_dashboard.daemon --wait) with no console window.
Extra arguments after `install` are passed to the daemon:

    python -m usb_dashboard.autostart install --brightness 80

Why a scheduled task and not the "Startup" folder or the registry's Run key:
a task can set the working directory (the package is run from the project folder,
not installed), restart the daemon if it crashes, and be delayed a few seconds so
that the USB screen and the other programs are ready. It needs no administrator
rights, since it runs as the current user, only while that user is logged on (which
the keyboard shortcuts need anyway: they belong to the user's desktop).

The task is described by an XML document, because the command-line form of
schtasks cannot set the working directory. Nothing is written outside the Task
Scheduler, apart from the daemon's log file (see default_log_path).
"""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from usb_dashboard.utils import platform_support

TASK_NAME = "USB Dashboard"
# The project folder: the one that contains the usb_dashboard package. The task
# starts there, so that `python -m usb_dashboard.daemon` finds the package and
# config.json.
PROJECT_DIR = Path(__file__).resolve().parent.parent
# Seconds to wait after logon before starting: the USB screen, the audio service and
# the monitoring programs (MSI Afterburner) are not always ready at the very first
# second, and the daemon has nothing to gain from racing them.
LOGON_DELAY = "PT15S"


# The functions below are small and take what they need as arguments, so that the
# parts that do not touch Windows (building the XML, choosing the interpreter, the
# command-line text) can be tested on their own, and only run_schtasks, the single
# place that starts another program, has to be faked.
def windowless_python(executable: str | None = None) -> Path:
    """The Python to run: pythonw.exe (no console window) if it is next to python.exe.

    A console window left open on the desktop for the whole session would be an
    annoyance; pythonw runs the same code without one.
    """
    python = Path(executable or sys.executable)
    candidate = python.with_name("pythonw.exe")
    return candidate if candidate.exists() else python


def default_log_path() -> Path:
    """Where the start-up daemon writes its messages (it has no console to print to).

    In the user's local application data, so that nothing is written in the project
    folder. Falls back on the home folder if LOCALAPPDATA is not set.
    """
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "usb-dashboard" / "daemon.log"


def daemon_arguments(extra: list[str], log: Path) -> str:
    """The command-line arguments of the daemon, as the single string a task wants."""
    # --wait: the screen may be absent or busy at logon, and may be unplugged later;
    # the daemon must keep retrying instead of giving up.
    # Quote only what needs it: a path with a space would otherwise be split into
    # two arguments by Windows.
    parts = ["-m", "usb_dashboard.daemon", "--wait", "--log", f'"{log}"']
    parts += [f'"{argument}"' if " " in argument else argument for argument in extra]
    return " ".join(parts)


def current_user() -> str:
    """The user the task runs as, as DOMAIN\\name (just the name if there is no domain).

    Windows wants the qualified form to match the logged-on user exactly; on a home
    computer the "domain" is the computer's name.
    """
    domain = os.environ.get("USERDOMAIN")
    return f"{domain}\\{getpass.getuser()}" if domain else getpass.getuser()


def build_task_xml(python: Path, arguments: str, working_dir: Path, user: str) -> str:
    """The Task Scheduler definition of the start-up task, as an XML document.

    Everything that comes from the machine (paths, user name) is escaped, since a
    path with an ampersand would otherwise produce invalid XML.
    """
    # Each setting is there for a reason: no time limit (the daemon never ends), no
    # stopping on battery (a laptop on battery should still show its dashboard),
    # one instance at most, and a few restarts if it crashes.
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Starts the USB screen dashboard when {escape(user)} logs in.</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
      <Delay>{LOGON_DELAY}</Delay>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(str(python))}</Command>
      <Arguments>{escape(arguments)}</Arguments>
      <WorkingDirectory>{escape(str(working_dir))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def run_schtasks(*arguments: str) -> subprocess.CompletedProcess:
    """Run schtasks.exe and return its result (output captured, no console window)."""
    # schtasks writes in the console's "OEM" code page (cp850 on a French Windows),
    # not in UTF-8: decoding it as UTF-8 crashes on the first accented letter.
    # errors="replace" keeps a wrongly decoded character from raising.
    return subprocess.run(["schtasks", *arguments], capture_output=True, text=True,
                          encoding="oem", errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW)


def install(extra: list[str] | None = None) -> Path:
    """Register (or replace) the start-up task; return the log file it will write.

    Raises RuntimeError with schtasks' own message if Windows refuses.
    """
    # Where the daemon will write once started by the task; also what we tell the user.
    log = default_log_path()
    # The log folder must exist before the first start: the daemon opens the file
    # for appending but does not create missing folders for the task's sake.
    log.parent.mkdir(parents=True, exist_ok=True)
    xml = build_task_xml(windowless_python(), daemon_arguments(extra or [], log),
                         PROJECT_DIR, current_user())
    # schtasks only reads the definition from a file, and wants UTF-16 (the
    # encoding the document declares).
    with tempfile.NamedTemporaryFile("w", suffix=".xml", encoding="utf-16", delete=False) as file:
        file.write(xml)
    try:
        # /F replaces an existing task of the same name: installing twice is fine.
        result = run_schtasks("/Create", "/TN", TASK_NAME, "/XML", file.name, "/F")
    finally:
        os.unlink(file.name)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip() or "schtasks failed")
    return log


def uninstall() -> bool:
    """Remove the start-up task; False if there was none.

    A daemon that is already running is not stopped: this only removes the task
    that would start it at the next logon.
    """
    return run_schtasks("/Delete", "/TN", TASK_NAME, "/F").returncode == 0


def status() -> str | None:
    """schtasks' description of the task (state, last and next run), or None if absent."""
    result = run_schtasks("/Query", "/TN", TASK_NAME, "/FO", "LIST", "/V")
    return result.stdout.strip() if result.returncode == 0 else None


def main(argv: list[str] | None = None) -> int:
    """The command line: install, uninstall or status. Returns the exit status."""
    # On Linux the same command line is served by autostart_linux (an XDG entry instead
    # of a scheduled task). The system is compared directly, not through the registry:
    # the registry would import this very module again when it runs as __main__.
    if platform_support.current_os() == platform_support.LINUX:
        from usb_dashboard import autostart_linux
        return autostart_linux.main(argv)
    parser = argparse.ArgumentParser(description="Start the dashboard when you log in to Windows.")
    parser.add_argument("action", choices=("install", "uninstall", "status"))
    # Whatever follows is for the daemon (for example --brightness 80). REMAINDER
    # keeps those options out of this parser, which would not know them.
    parser.add_argument("daemon_args", nargs=argparse.REMAINDER,
                        help="extra arguments for the daemon (install only)")
    args = parser.parse_args(argv)
    if args.action == "install":
        # Registering can fail (policy, a locked-down account): say so plainly and
        # give a failing exit status, so that scripts can tell.
        try:
            log = install(args.daemon_args)
        except RuntimeError as error:
            print(f"Could not register the task: {error}", file=sys.stderr)
            return 1
        print(f'Registered "{TASK_NAME}": the dashboard starts at your next logon.')
        print(f"Messages are written to {log}")
        return 0
    if args.action == "uninstall":
        print("Removed." if uninstall() else "There was no start-up task.")
        return 0
    # status prints schtasks' own report (state, last run, next run, command), which
    # is what is needed to find out why the dashboard did not appear.
    description = status()
    print(description if description else "Not registered.")
    return 0 if description else 1


if __name__ == "__main__":
    sys.exit(main())
