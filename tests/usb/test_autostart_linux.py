"""Tests of the Linux start-up entry, with temporary configuration and state folders.

The XDG folders are set to a temporary directory, so nothing is written in the real
home folder. The file's content is checked as text: the .desktop format is a list of
"key=value" lines.
"""

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from usb_dashboard import autostart_linux


class PathsTest(unittest.TestCase):
    """The folders: XDG variables first, the standard defaults when they are not set."""

    def setUp(self):
        """A temporary home, with the XDG variables pointing into it."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / "cfg"),
                                               "XDG_STATE_HOME": str(self.home / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_entry_is_in_the_xdg_autostart_folder(self):
        """$XDG_CONFIG_HOME/autostart/usb-dashboard.desktop."""
        self.assertEqual(autostart_linux.entry_path(),
                         self.home / "cfg" / "autostart" / "usb-dashboard.desktop")

    def test_the_log_is_in_the_xdg_state_folder(self):
        """$XDG_STATE_HOME/usb-dashboard/daemon.log."""
        self.assertEqual(autostart_linux.default_log_path(),
                         self.home / "state" / "usb-dashboard" / "daemon.log")

    def test_the_defaults_are_under_the_home_folder(self):
        """Without the variables: ~/.config and ~/.local/state."""
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(autostart_linux.Path, "home", return_value=self.home):
            self.assertEqual(autostart_linux.entry_path(),
                             self.home / ".config" / "autostart" / "usb-dashboard.desktop")
            self.assertEqual(autostart_linux.default_log_path(),
                             self.home / ".local" / "state" / "usb-dashboard" / "daemon.log")

    def test_an_empty_variable_counts_as_not_set(self):
        """XDG_CONFIG_HOME="" falls back on the default, as the standard says."""
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": ""}), \
                mock.patch.object(autostart_linux.Path, "home", return_value=self.home):
            self.assertEqual(autostart_linux.config_home(), self.home / ".config")


class QuoteTest(unittest.TestCase):
    """Arguments of the Exec line: quoted only when needed, and escaped inside quotes."""

    def test_plain_arguments_are_not_quoted(self):
        """No space and no special character: as they are."""
        self.assertEqual(autostart_linux.quote("--wait"), "--wait")
        self.assertEqual(autostart_linux.quote("/usr/bin/python3"), "/usr/bin/python3")

    def test_a_space_is_quoted(self):
        """A path with a space goes in double quotes."""
        self.assertEqual(autostart_linux.quote("/home/me/my dashboard/x.log"),
                         '"/home/me/my dashboard/x.log"')

    def test_special_characters_are_escaped(self):
        """Inside the quotes, $ ` \\ and " get a backslash; % is doubled (a field code)."""
        self.assertEqual(autostart_linux.quote('a"b$c`d\\e%f g'),
                         '"a\\"b\\$c\\`d\\\\e%%f g"')


class DesktopEntryTest(unittest.TestCase):
    """The text of the entry: what the desktops read to start the daemon at login."""

    def setUp(self):
        """The entry for a fixed interpreter, folder and log file."""
        self.text = autostart_linux.desktop_entry("/usr/bin/python3", ["--brightness", "80"],
                                                  Path("/state/daemon.log"),
                                                  Path("/opt/usb-dashboard"))
        self.lines = self.text.splitlines()

    def test_it_is_a_desktop_application_entry(self):
        """The header and the type are what the standard requires."""
        self.assertEqual(self.lines[0], "[Desktop Entry]")
        self.assertIn("Type=Application", self.lines)

    def test_the_daemon_is_started_with_its_options(self):
        """The Exec line runs the daemon module with --wait, --log and the extra options."""
        exec_line = next(line for line in self.lines if line.startswith("Exec="))
        log = autostart_linux.quote(str(Path("/state/daemon.log")))
        self.assertEqual(exec_line, f"Exec=/usr/bin/python3 -m usb_dashboard.daemon --wait "
                                    f"--log {log} --brightness 80")

    def test_it_runs_from_the_project_folder(self):
        """Path is the folder that holds the package."""
        self.assertIn(f"Path={Path('/opt/usb-dashboard')}", self.lines)

    def test_gnome_is_told_to_start_it(self):
        """The GNOME switch and no terminal."""
        self.assertIn("X-GNOME-Autostart-enabled=true", self.lines)
        self.assertIn("Terminal=false", self.lines)

    def test_the_real_project_folder_is_used_by_default(self):
        """install() writes the project folder of this package."""
        self.assertTrue(autostart_linux.PROJECT_DIR.joinpath("usb_dashboard").is_dir())


class InstallTest(unittest.TestCase):
    """Writing, reading and removing the entry, in a temporary home."""

    def setUp(self):
        """Temporary configuration and state folders."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / "cfg"),
                                               "XDG_STATE_HOME": str(self.home / "state")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_writes_the_entry_and_the_log_folder(self):
        """The file exists with the daemon's command; the log folder is created too."""
        path = autostart_linux.install(["--brightness", "80"])
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertIn("Exec=", text)
        self.assertIn("--brightness 80", text)
        log = self.home / "state" / "usb-dashboard" / "daemon.log"
        self.assertIn(f"--log {autostart_linux.quote(str(log))}", text)
        self.assertTrue((self.home / "state" / "usb-dashboard").is_dir())

    def test_install_twice_replaces_the_entry(self):
        """Installing again rewrites the file: no duplicate, the last options win."""
        autostart_linux.install(["--brightness", "10"])
        autostart_linux.install(["--brightness", "90"])
        text = autostart_linux.entry_path().read_text(encoding="utf-8")
        self.assertIn("--brightness 90", text)
        self.assertNotIn("--brightness 10", text)

    def test_status_reads_the_entry_back(self):
        """The text of the entry while it exists; None once it is removed."""
        self.assertIsNone(autostart_linux.status())
        autostart_linux.install()
        self.assertIn("[Desktop Entry]", autostart_linux.status())

    def test_uninstall_removes_it_and_says_whether_there_was_one(self):
        """True when removed; False the second time."""
        autostart_linux.install()
        self.assertTrue(autostart_linux.uninstall())
        self.assertFalse(autostart_linux.entry_path().exists())
        self.assertFalse(autostart_linux.uninstall())

    def test_install_reports_a_folder_that_cannot_be_written(self):
        """A write error: the CLI says so and fails, without a traceback."""
        with mock.patch.object(autostart_linux, "install", side_effect=OSError("read-only")), \
                mock.patch("sys.stderr", new=io.StringIO()) as errors:
            self.assertEqual(autostart_linux.main(["install"]), 1)
        self.assertIn("read-only", errors.getvalue())


class MainTest(unittest.TestCase):
    """The command line: the same three actions as on Windows."""

    def setUp(self):
        """Temporary folders, as in InstallTest."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": directory.name,
                                               "XDG_STATE_HOME": directory.name})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_status_uninstall(self):
        """Each action prints its answer and returns its status."""
        with mock.patch("sys.stdout", new=io.StringIO()) as out:
            self.assertEqual(autostart_linux.main(["install", "--brightness", "80"]), 0)
            self.assertIn("starts at your next login", out.getvalue())
            self.assertEqual(autostart_linux.main(["status"]), 0)
            self.assertEqual(autostart_linux.main(["uninstall"]), 0)
            self.assertIn("Removed.", out.getvalue())
        with mock.patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(autostart_linux.main(["status"]), 1)  # gone: a failing status

    def test_uninstall_without_an_entry_says_so(self):
        """Nothing to remove: a message, and still a success."""
        with mock.patch("sys.stdout", new=io.StringIO()) as out:
            self.assertEqual(autostart_linux.main(["uninstall"]), 0)
        self.assertIn("no autostart entry", out.getvalue())


if __name__ == "__main__":
    unittest.main()
