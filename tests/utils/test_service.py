"""The two services: what each one starts, where it logs, and how its task is described."""

import unittest
from pathlib import Path
from unittest import mock

from dashboard.utils import autostart
from dashboard.utils.service import API, USB


class ServicesTest(unittest.TestCase):
    """USB and API are two programs, each with its own module, log file and task."""

    def test_the_usb_screen_runs_the_daemon_with_wait(self):
        """The USB screen keeps retrying the screen at logon, as before."""
        arguments = autostart.daemon_arguments([], Path("C:/logs/daemon.log"), USB)
        self.assertTrue(arguments.startswith("-m dashboard.usb.daemon --wait --log"))

    def test_the_api_runs_the_metrics_api_without_wait(self):
        """The API has no screen to wait for: its arguments are its own."""
        arguments = autostart.daemon_arguments([], Path("C:/logs/api.log"), API)
        self.assertTrue(arguments.startswith("-m dashboard.api.metrics_api --lan --log"))
        self.assertNotIn("--wait", arguments)

    def test_the_api_starts_before_the_usb_screen(self):
        """The USB screen reads the API, so its task waits longer after logon."""
        self.assertLess(int(API.delay[2:-1]), int(USB.delay[2:-1]))

    def test_each_service_logs_to_its_own_file(self):
        """The two logs never share a file: one program can be read without the other."""
        with mock.patch.dict("os.environ", {"LOCALAPPDATA": "C:/data"}):
            self.assertEqual(autostart.default_log_path(USB), Path("C:/data/dashboard/daemon.log"))
            self.assertEqual(autostart.default_log_path(API), Path("C:/data/dashboard/api.log"))

    def test_each_service_has_its_own_task_and_entry(self):
        """Two different names: installing or removing one leaves the other alone."""
        self.assertNotEqual(USB.task, API.task)
        self.assertNotEqual(USB.entry, API.entry)

    def test_the_task_is_described_for_its_service(self):
        """The Windows task says what it starts, and when."""
        xml = autostart.build_task_xml(Path("C:/Python/pythonw.exe"), "-m x", Path("C:/p"),
                                       "PC\\me", API.description)
        self.assertIn(f"{API.description} when PC\\me logs in.", xml)


if __name__ == "__main__":
    unittest.main()
