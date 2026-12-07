"""Start a dashboard service at logon on Windows: a scheduled task of the current user.

    python -m dashboard.usb.autostart install     # register the USB screen's task
    python -m dashboard.api.autostart install     # register the API's task
    ... status | uninstall

Each service has its own task (see service.py), so one can run without the other. The task
runs when the user logs in, after a short delay, and restarts the program if it crashes. No
administrator rights are needed: the task belongs to the current user only.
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

from dashboard.utils import platform_support
from dashboard.utils.service import USB, Service

# The project folder: the one that contains the dashboard package (this file is in
# dashboard/utils/). Each task starts there, so that `python -m ...` finds the package and
# config.json.
PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
# The USB screen's task name, kept for the existing callers and their tests.
TASK_NAME = USB.task


# The functions below are small and take what they need as arguments, so that the parts that
# do not touch Windows (the XML, the interpreter, the command-line text) can be tested on their
# own, and only run_schtasks, the single place that starts another program, has to be faked.
def windowless_python(executable: str | None = None) -> Path:
    """The Python to run: pythonw.exe (no console window) if it is next to python.exe.

    A console window left open on the desktop for the whole session would be an
    annoyance; pythonw runs the same code without one.
    """
    python = Path(executable or sys.executable)
    candidate = python.with_name("pythonw.exe")
    return candidate if candidate.exists() else python


def default_log_path(service: Service = USB) -> Path:
    """Where the service writes its messages (it has no console to print to).

    In the user's local application data, so that nothing is written in the project folder.
    Falls back on the home folder if LOCALAPPDATA is not set.
    """
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return base / "dashboard" / service.log_name


def daemon_arguments(extra: list[str], log: Path, service: Service = USB) -> str:
    """The command-line arguments of the service, as the single string a task wants."""
    # Quote only what needs it: a path with a space would otherwise be split into two
    # arguments by Windows.
    parts = ["-m", service.module, *service.arguments, "--log", f'"{log}"']
    parts += [f'"{argument}"' if " " in argument else argument for argument in extra]
    return " ".join(parts)


def current_user() -> str:
    """The user the task runs as, as DOMAIN\\name (just the name if there is no domain).

    Windows wants the qualified form to match the logged-on user exactly; on a home
    computer the "domain" is the computer's name.
    """
    domain = os.environ.get("USERDOMAIN")
    return f"{domain}\\{getpass.getuser()}" if domain else getpass.getuser()


def build_task_xml(python: Path, arguments: str, working_dir: Path, user: str,
                   description: str = USB.description, delay: str = USB.delay) -> str:
    """The Task Scheduler definition of a start-up task, as an XML document.

    Everything that comes from the machine (paths, user name) is escaped, since a path with an
    ampersand would otherwise produce invalid XML.
    """
    # Each setting is there for a reason: no time limit (the program never ends), no stopping on
    # battery (a laptop on battery should still show its dashboard), one instance at most, and a
    # few restarts if it crashes. The priority is set because Task Scheduler's default (7) is
    # below normal: when another program keeps every core busy (a Gradle build, a game), a
    # below-normal process barely runs, and the API then took seconds to answer, so its
    # clients timed out. 4 is the normal priority class, the same as a program started by hand.
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{escape(description)} when {escape(user)} logs in.</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
      <Delay>{delay}</Delay>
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
    <Priority>4</Priority>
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
    # schtasks writes in the console's "OEM" code page (cp850 on a French Windows), not in
    # UTF-8: decoding it as UTF-8 crashes on the first accented letter. errors="replace" keeps a
    # wrongly decoded character from raising.
    return subprocess.run(["schtasks", *arguments], capture_output=True, text=True,
                          encoding="oem", errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW)


def install(extra: list[str] | None = None, service: Service = USB) -> Path:
    """Register (or replace) the service's task; return the log file it will write.

    Raises RuntimeError with schtasks' own message if Windows refuses.
    """
    log = default_log_path(service)
    # The log folder must exist before the first start: the program opens the file for appending
    # but does not create missing folders for the task's sake.
    log.parent.mkdir(parents=True, exist_ok=True)
    xml = build_task_xml(windowless_python(), daemon_arguments(extra or [], log, service),
                         PROJECT_DIR, current_user(), service.description, service.delay)
    # schtasks only reads the definition from a file, and wants UTF-16 (the encoding the document
    # declares).
    with tempfile.NamedTemporaryFile("w", suffix=".xml", encoding="utf-16", delete=False) as file:
        file.write(xml)
    try:
        # /F replaces an existing task of the same name: installing twice is fine.
        result = run_schtasks("/Create", "/TN", service.task, "/XML", file.name, "/F")
    finally:
        os.unlink(file.name)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip() or "schtasks failed")
    return log


def uninstall(service: Service = USB) -> bool:
    """Remove the service's task; False if there was none.

    A program that is already running is not stopped: this only removes the task that would
    start it at the next logon.
    """
    return run_schtasks("/Delete", "/TN", service.task, "/F").returncode == 0


def status(service: Service = USB) -> str | None:
    """schtasks' description of the task (state, last and next run), or None if absent."""
    result = run_schtasks("/Query", "/TN", service.task, "/FO", "LIST", "/V")
    return result.stdout.strip() if result.returncode == 0 else None


def main(argv: list[str] | None = None, service: Service = USB) -> int:
    """The command line: install, uninstall or status. Returns the exit status."""
    # On Linux the same command line is served by autostart_linux (an XDG entry instead of a
    # scheduled task). The system is compared directly, not through the registry.
    if platform_support.current_os() == platform_support.LINUX:
        from dashboard.utils import autostart_linux
        return autostart_linux.main(argv, service)
    parser = argparse.ArgumentParser(description=f"{service.description} when you log in to Windows.")
    parser.add_argument("action", choices=("install", "uninstall", "status"))
    # Whatever follows is for the program (for example --brightness 80). REMAINDER keeps those
    # options out of this parser, which would not know them.
    parser.add_argument("daemon_args", nargs=argparse.REMAINDER,
                        help="extra arguments for the program (install only)")
    args = parser.parse_args(argv)
    if args.action == "install":
        # Registering can fail (policy, a locked-down account): say so plainly and give a failing
        # exit status, so that scripts can tell.
        try:
            log = install(args.daemon_args, service)
        except RuntimeError as error:
            print(f"Could not register the task: {error}", file=sys.stderr)
            return 1
        print(f'Registered "{service.task}": it starts at your next logon.')
        print(f"Messages are written to {log}")
        return 0
    if args.action == "uninstall":
        print("Removed." if uninstall(service) else "There was no start-up task.")
        return 0
    # status prints schtasks' own report (state, last run, next run, command), which is what is
    # needed to find out why the program did not appear.
    description = status(service)
    print(description if description else "Not registered.")
    return 0 if description else 1
