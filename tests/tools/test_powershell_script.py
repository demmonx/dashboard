"""Tests of tools/dashboard.ps1, the PowerShell script that controls the daemon.

The script's real work (starting and stopping a scheduled task) changes the machine,
so the tests never run those actions. They check what can be checked safely: that the
script parses, that it documents every action it accepts, that it stays plain ASCII
(Windows PowerShell 5.1 reads a script without a byte-order mark as ANSI, so an accented
character would be corrupted), and that it agrees with the Python module that registers
the task it controls.
"""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

from dashboard.utils import autostart
from dashboard.utils.service import API, USB

SCRIPT = Path(__file__).resolve().parent.parent.parent / "tools" / "dashboard.ps1"
ACTIONS = ("status", "start", "stop", "restart", "logs", "install", "uninstall", "help")

# Without PowerShell (another operating system) these tests cannot run; the project is
# for Windows, where it is always there.
POWERSHELL = shutil.which("powershell")


def run_powershell(*arguments: str) -> subprocess.CompletedProcess:
    """Run Windows PowerShell with no profile and no execution-policy obstacle."""
    return subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", *arguments],
                          capture_output=True, text=True, encoding="oem", errors="replace",
                          timeout=60)


class ScriptTextTest(unittest.TestCase):
    """What the script says, read as text: no PowerShell needed."""

    def setUp(self):
        """The script's source."""
        self.text = SCRIPT.read_text(encoding="ascii")

    def test_the_script_is_plain_ascii(self):
        """An accented character would be corrupted by Windows PowerShell 5.1."""
        SCRIPT.read_bytes().decode("ascii")  # raises UnicodeDecodeError otherwise

    def test_each_service_controls_the_task_that_autostart_registers(self):
        """Each service's task name and module must be the ones dashboard.utils registers."""
        for service in (USB, API):
            self.assertIn(f"Task = '{service.task}'", self.text)
            command_module = "dashboard.usb.autostart" if service is USB else "dashboard.api.autostart"
            self.assertIn(f"Module = '{command_module}'", self.text)

    def test_each_service_reads_the_log_it_writes(self):
        """Each service's log name must be the one its start-up task passes to the program."""
        self.assertIn("Join-Path $env:LOCALAPPDATA ('dashboard\\' + $Current.Log)", self.text)
        for service in (USB, API):
            self.assertIn(f"Log = '{service.log_name}'", self.text)
            self.assertEqual(autostart.default_log_path(service).name, service.log_name)

    def test_every_action_is_accepted_and_documented(self):
        """Each action is in the parameter's list and has a line in the help."""
        validate = re.search(r"ValidateSet\(([^)]*)\)", self.text).group(1)
        for action in ACTIONS:
            self.assertIn(f"'{action}'", validate)
            self.assertRegex(self.text, rf"(?m)^\s+{action}\s+\S")

    def test_each_service_is_recognised_by_its_command_line(self):
        """Only processes that run the service may be stopped, never other Python programs."""
        self.assertIn(r"Pattern = 'dashboard\.usb\.daemon'", self.text)
        self.assertIn(r"Pattern = 'dashboard\.api\.metrics_api'", self.text)


@unittest.skipIf(POWERSHELL is None, "PowerShell is not available")
class ScriptRunTest(unittest.TestCase):
    """The script, run by PowerShell, through actions that change nothing."""

    def test_the_script_parses_without_errors(self):
        """A syntax error would only show when somebody runs the script."""
        command = ("$errors = $null; "
                   f"[void][System.Management.Automation.Language.Parser]::ParseFile('{SCRIPT}', "
                   "[ref]$null, [ref]$errors); "
                   "if ($errors) { $errors | ForEach-Object { $_.Message }; exit 1 }")
        result = run_powershell("-Command", command)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_help_action_lists_every_action(self):
        """help changes nothing and describes what the script can do."""
        result = run_powershell("-File", str(SCRIPT), "help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for action in ACTIONS:
            self.assertIn(action, result.stdout)

    def test_an_unknown_action_is_refused(self):
        """A typo must not silently do something else."""
        result = run_powershell("-File", str(SCRIPT), "explode")
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
