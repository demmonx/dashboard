"""Tests of the start-up task: its definition, and the schtasks commands (faked)."""

import io
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from dashboard.utils import autostart
from dashboard.utils.service import USB

NAMESPACE = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


# The task definition is XML in a namespace; tests parse it back instead of
# comparing text, so that harmless changes (indentation, attribute order) do not
# break them, while a missing or misplaced element does.
def completed(code=0, out="", err=""):
    """A fake result of subprocess.run."""
    return mock.Mock(returncode=code, stdout=out, stderr=err)


# schtasks is a Windows tool that changes the machine, so the tests never run it:
# run_schtasks is replaced by a fake that records its arguments. What is tested is
# what this module controls: the task definition, the arguments and the messages.


class TaskXmlTest(unittest.TestCase):
    """build_task_xml(): the definition that Windows registers."""

    def build(self, **changes):
        """The XML for a plain case, parsed so that tests can query it."""
        values = dict(python=Path("C:/Python/pythonw.exe"), arguments="-m dashboard.usb.daemon",
                      working_dir=Path("C:/projects/dashboard"), user="PC\\me")
        values.update(changes)
        return ET.fromstring(autostart.build_task_xml(**values).split("?>", 1)[1])

    def test_it_is_a_logon_task_for_the_user(self):
        """The task starts at the logon of the given user, after a short delay."""
        root = self.build()
        trigger = root.find("t:Triggers/t:LogonTrigger", NAMESPACE)
        self.assertEqual(trigger.findtext("t:UserId", namespaces=NAMESPACE), "PC\\me")
        self.assertEqual(trigger.findtext("t:Delay", namespaces=NAMESPACE), USB.delay)

    def test_it_runs_without_elevated_rights(self):
        """No administrator rights are asked for, and it needs the user's desktop."""
        principal = self.build().find("t:Principals/t:Principal", NAMESPACE)
        self.assertEqual(principal.findtext("t:RunLevel", namespaces=NAMESPACE), "LeastPrivilege")
        self.assertEqual(principal.findtext("t:LogonType", namespaces=NAMESPACE), "InteractiveToken")

    def test_the_command_and_working_directory(self):
        """The action runs the interpreter with the arguments, in the project folder."""
        action = self.build().find("t:Actions/t:Exec", NAMESPACE)
        self.assertEqual(action.findtext("t:Command", namespaces=NAMESPACE),
                         str(Path("C:/Python/pythonw.exe")))
        self.assertEqual(action.findtext("t:Arguments", namespaces=NAMESPACE),
                         "-m dashboard.usb.daemon")
        self.assertEqual(action.findtext("t:WorkingDirectory", namespaces=NAMESPACE),
                         str(Path("C:/projects/dashboard")))

    def test_the_daemon_is_never_stopped_by_a_time_limit(self):
        """The daemon runs for the whole session, and restarts if it crashes."""
        settings = self.build().find("t:Settings", NAMESPACE)
        self.assertEqual(settings.findtext("t:ExecutionTimeLimit", namespaces=NAMESPACE), "PT0S")
        self.assertEqual(settings.findtext("t:RestartOnFailure/t:Count", namespaces=NAMESPACE), "3")
        self.assertEqual(settings.findtext("t:StopIfGoingOnBatteries", namespaces=NAMESPACE), "false")

    def test_it_runs_at_normal_priority(self):
        """Without a priority a task runs below normal, and a busy machine starves it.

        A Gradle build on every core kept the API from answering for seconds: the
        clients timed out. Priority 4 is the normal priority class.
        """
        settings = self.build().find("t:Settings", NAMESPACE)
        self.assertEqual(settings.findtext("t:Priority", namespaces=NAMESPACE), "4")

    def test_special_characters_are_escaped(self):
        """A path with an ampersand must not break the XML."""
        action = self.build(working_dir=Path("C:/R&D/<dash>")).find("t:Actions/t:Exec", NAMESPACE)
        self.assertEqual(action.findtext("t:WorkingDirectory", namespaces=NAMESPACE),
                         str(Path("C:/R&D/<dash>")))


class HelpersTest(unittest.TestCase):
    """The small functions that choose the interpreter, the log and the arguments."""

    def test_pythonw_is_preferred_when_it_exists(self):
        """The windowless interpreter is used if it sits next to python.exe."""
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "pythonw.exe").write_text("")
            python = Path(directory) / "python.exe"
            self.assertEqual(autostart.windowless_python(str(python)),
                             Path(directory) / "pythonw.exe")

    def test_python_is_used_when_there_is_no_pythonw(self):
        """Without pythonw the plain interpreter is the fallback."""
        with tempfile.TemporaryDirectory() as directory:
            python = Path(directory) / "python.exe"
            self.assertEqual(autostart.windowless_python(str(python)), python)

    def test_the_log_is_in_the_local_application_data(self):
        """The log goes under LOCALAPPDATA, away from the project folder."""
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "C:\\Data"}):
            self.assertEqual(autostart.default_log_path(),
                             Path("C:\\Data") / "dashboard" / "daemon.log")

    def test_the_log_falls_back_on_the_home_folder(self):
        """Without LOCALAPPDATA the home folder is used."""
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": ""}):
            self.assertEqual(autostart.default_log_path().parents[1], Path.home())

    def test_daemon_arguments_wait_and_log(self):
        """The daemon waits for the screen and logs to the given file."""
        text = autostart.daemon_arguments([], Path("C:/log dir/daemon.log"))
        self.assertTrue(text.startswith("-m dashboard.usb.daemon --wait --log "))
        self.assertIn('"' + str(Path("C:/log dir/daemon.log")) + '"', text)

    def test_extra_arguments_are_passed_and_quoted_when_needed(self):
        """Extra arguments follow, and one with a space is quoted."""
        text = autostart.daemon_arguments(["--brightness", "80", "--config", "my config.xml"],
                                          Path("log"))
        self.assertTrue(text.endswith('--brightness 80 --config "my config.xml"'))

    def test_current_user_with_and_without_a_domain(self):
        """The user is DOMAIN\\\\name, or just the name without a domain."""
        with mock.patch.dict(os.environ, {"USERDOMAIN": "PC"}), \
                mock.patch.object(autostart.getpass, "getuser", return_value="me"):
            self.assertEqual(autostart.current_user(), "PC\\me")
        with mock.patch.dict(os.environ, {"USERDOMAIN": ""}), \
                mock.patch.object(autostart.getpass, "getuser", return_value="me"):
            self.assertEqual(autostart.current_user(), "me")


class CommandsTest(unittest.TestCase):
    """install(), uninstall() and status(), with schtasks replaced by a fake."""

    def test_install_registers_the_task_from_an_xml_file(self):
        """schtasks is given a UTF-16 XML file, which is removed afterwards."""
        # The file only exists during the call to schtasks, so what it contains has to
        # be captured inside the fake.
        seen = {}

        def fake(*arguments):
            """Remember the arguments and the file's content at the time of the call."""
            seen["arguments"] = arguments
            seen["content"] = Path(arguments[arguments.index("/XML") + 1]).read_text(
                encoding="utf-16")
            seen["path"] = arguments[arguments.index("/XML") + 1]
            return completed()

        with mock.patch.object(autostart, "run_schtasks", side_effect=fake), \
                mock.patch.object(autostart, "default_log_path",
                                  return_value=Path(tempfile.gettempdir()) / "ud-test" / "d.log"):
            log = autostart.install(["--brightness", "80"])
        self.assertIn("/Create", seen["arguments"])
        self.assertIn(autostart.TASK_NAME, seen["arguments"])
        self.assertIn("/F", seen["arguments"])  # replace an existing task: installing twice is fine
        self.assertIn("--brightness 80", seen["content"])
        self.assertFalse(os.path.exists(seen["path"]))
        self.assertTrue(log.parent.is_dir())

    def test_install_reports_the_refusal(self):
        """When Windows refuses, its message is raised."""
        with mock.patch.object(autostart, "run_schtasks",
                               return_value=completed(1, err="Access is denied.")):
            with self.assertRaisesRegex(RuntimeError, "Access is denied"):
                autostart.install()

    def test_install_reports_an_empty_refusal(self):
        """Even without a message, a failure is an error."""
        with mock.patch.object(autostart, "run_schtasks", return_value=completed(1)):
            with self.assertRaisesRegex(RuntimeError, "schtasks failed"):
                autostart.install()

    def test_uninstall(self):
        """uninstall() tells whether a task was removed."""
        with mock.patch.object(autostart, "run_schtasks", return_value=completed(0)) as run:
            self.assertTrue(autostart.uninstall())
        self.assertIn("/Delete", run.call_args[0])
        with mock.patch.object(autostart, "run_schtasks", return_value=completed(1)):
            self.assertFalse(autostart.uninstall())

    def test_status(self):
        """status() gives the task's description, or None when there is none."""
        with mock.patch.object(autostart, "run_schtasks",
                               return_value=completed(0, out="  TaskName: x  \n")):
            self.assertEqual(autostart.status(), "TaskName: x")
        with mock.patch.object(autostart, "run_schtasks", return_value=completed(1)):
            self.assertIsNone(autostart.status())

    def test_run_schtasks_calls_the_windows_tool(self):
        """The real wrapper runs schtasks.exe with the arguments, capturing the output."""
        with mock.patch.object(autostart.subprocess, "run", return_value=completed()) as run:
            autostart.run_schtasks("/Query")
        self.assertEqual(run.call_args[0][0], ["schtasks", "/Query"])

    def test_the_output_is_decoded_with_the_oem_code_page(self):
        """schtasks does not write UTF-8: accents in its messages must not crash."""
        with mock.patch.object(autostart.subprocess, "run", return_value=completed()) as run:
            autostart.run_schtasks("/Query")
        self.assertEqual(run.call_args[1]["encoding"], "oem")
        self.assertEqual(run.call_args[1]["errors"], "replace")


class MainTest(unittest.TestCase):
    """The command line."""

    def run_main(self, *arguments):
        """Run main(); return (exit status, standard output, error output)."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            status = autostart.main(list(arguments))
        return status, out.getvalue(), err.getvalue()

    def test_install_prints_where_the_log_is(self):
        """After installing, the user is told when it starts and where the log is."""
        with mock.patch.object(autostart, "install", return_value=Path("log.txt")) as install:
            status, out, _ = self.run_main("install", "--brightness", "80")
        install.assert_called_once_with(["--brightness", "80"], USB)
        self.assertEqual(status, 0)
        self.assertIn("log.txt", out)

    def test_install_failure_gives_a_failing_status(self):
        """A refusal is reported on the error output."""
        with mock.patch.object(autostart, "install", side_effect=RuntimeError("denied")):
            status, _, err = self.run_main("install")
        self.assertEqual(status, 1)
        self.assertIn("denied", err)

    def test_uninstall(self):
        """uninstall says what happened."""
        with mock.patch.object(autostart, "uninstall", return_value=True):
            self.assertIn("Removed", self.run_main("uninstall")[1])
        with mock.patch.object(autostart, "uninstall", return_value=False):
            self.assertIn("no start-up task", self.run_main("uninstall")[1])

    def test_status(self):
        """status prints the description, or says the task is missing (failing status)."""
        with mock.patch.object(autostart, "status", return_value="TaskName: x"):
            self.assertEqual(self.run_main("status")[:2], (0, "TaskName: x\n"))
        with mock.patch.object(autostart, "status", return_value=None):
            self.assertEqual(self.run_main("status")[0], 1)

    def test_an_unknown_action_is_refused(self):
        """Only install, uninstall and status exist."""
        with mock.patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            autostart.main(["explode"])


class LinuxDispatchTest(unittest.TestCase):
    """On Linux, the same command line is served by autostart_linux (the Windows task is not touched)."""

    def test_the_command_line_goes_to_the_linux_module(self):
        """main() hands the arguments to autostart_linux.main() when the system is Linux."""
        from dashboard.utils import platform_support
        from dashboard.utils.service import USB
        with mock.patch.object(platform_support, "current_os",
                               return_value=platform_support.LINUX),                 mock.patch("dashboard.utils.autostart_linux.main", return_value=0) as linux_main,                 mock.patch.object(autostart, "run_schtasks") as schtasks:
            self.assertEqual(autostart.main(["status"]), 0)
        linux_main.assert_called_once_with(["status"], USB)
        schtasks.assert_not_called()


if __name__ == "__main__":
    unittest.main()
