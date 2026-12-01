"""Tests of tools/usb_dashboard.ps1, the PowerShell script that controls the daemon.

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

from usb_dashboard import autostart

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "usb_dashboard.ps1"
ACTIONS = ("status", "start", "stop", "restart", "logs", "install", "uninstall", "editor", "help")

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

    def test_it_controls_the_task_that_autostart_registers(self):
        """The task name must be the one usb_dashboard.autostart registers."""
        self.assertIn(f"$TaskName = '{autostart.TASK_NAME}'", self.text)

    def test_it_reads_the_log_that_the_daemon_writes(self):
        """The log path must be the one the start-up task passes to the daemon."""
        match = re.search(r"Join-Path \$env:LOCALAPPDATA '([^']+)'", self.text)
        self.assertIsNotNone(match)
        # Compare the last two parts of the path (folder and file name): the first
        # part is the user's local application data folder, which differs per machine.
        self.assertEqual(Path(match.group(1)).parts, autostart.default_log_path().parts[-2:])

    def test_every_action_is_accepted_and_documented(self):
        """Each action is in the parameter's list and has a line in the help."""
        validate = re.search(r"ValidateSet\(([^)]*)\)", self.text).group(1)
        for action in ACTIONS:
            self.assertIn(f"'{action}'", validate)
            self.assertRegex(self.text, rf"(?m)^\s+{action}\s+\S")

    def test_the_editor_action_starts_the_editor_module(self):
        """The editor action must launch the package's editor, not something else."""
        self.assertIn("usb_dashboard.editor", self.text)

    def test_the_editor_action_can_open_a_given_configuration_file(self):
        """-Config must reach the editor's own --config option."""
        self.assertIn("[string]$Config", self.text)
        self.assertIn("'--config'", self.text)

    def test_the_daemon_is_recognised_by_its_command_line(self):
        """Only processes that run the daemon may be stopped, never other Python programs."""
        self.assertIn(r"usb_dashboard\.daemon", self.text)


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
