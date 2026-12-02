"""The Linux control script: it names the same services, logs and entries as dashboard.utils."""

import shutil
import subprocess
import unittest
from pathlib import Path

from dashboard.utils.service import API, USB

SCRIPT = Path(__file__).resolve().parent.parent.parent / "tools" / "dashboard.sh"


class ScriptTextTest(unittest.TestCase):
    """What the script says must match the service definitions."""

    @classmethod
    def setUpClass(cls):
        cls.text = SCRIPT.read_text(encoding="utf-8")

    def test_it_is_a_bash_script_that_stops_at_errors(self):
        """A shebang, and set -eu: a failing step stops the job."""
        self.assertTrue(self.text.startswith("#!/usr/bin/env bash"))
        self.assertIn("set -eu", self.text)

    def test_each_service_has_the_module_and_arguments_of_dashboard_utils(self):
        """The script starts the same program, with the same arguments, as the start-up task."""
        for service in (USB, API):
            self.assertIn(f'MODULE="{service.module}"', self.text)
            self.assertIn(f'ARGS="{" ".join(service.arguments)}"', self.text)

    def test_each_service_has_the_log_and_the_autostart_entry_of_dashboard_utils(self):
        """Status and logs read the same file the program writes, and install the same entry."""
        for service in (USB, API):
            self.assertIn(f'LOG_NAME="{service.log_name}"', self.text)
            self.assertIn(f'ENTRY="{service.entry}"', self.text)

    def test_every_action_is_accepted_and_documented(self):
        """Each action has a case branch and a line in the help."""
        for action in ("status", "start", "stop", "restart", "logs", "install", "uninstall"):
            self.assertRegex(self.text, rf"(?m)^\s+{action}\)")
            self.assertRegex(self.text, rf"(?m)^#\s+.*\b{action}\b")


class ScriptSyntaxTest(unittest.TestCase):
    """bash -n: the script parses, without running anything."""

    def test_the_script_parses(self):
        """Skipped where there is no bash on the machine."""
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("no bash on this machine")
        result = subprocess.run([bash, "-n", str(SCRIPT)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
