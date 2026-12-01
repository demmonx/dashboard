"""Tests of the daemon's logic, with fake widgets and a fake screen."""

import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from usb_dashboard import config, daemon
from usb_dashboard.config import Config, Page, WidgetConfig
from usb_dashboard.pages import PageSwitcher
from usb_dashboard.usb_screen import HEIGHT, WIDTH


# The daemon is hard to test as a whole (it needs a screen and a clock), so its
# logic is split into small functions that take what they need as arguments. These
# tests give them fake widgets and a fake screen: no hardware, no sleeping.


class FakeWidget:
    """A widget that fills its rectangle with a colour that can be changed."""

    size = (20, 10)
    id = "fake"
    update_seconds = 0.0  # reads at every refresh, like a clock

    def __init__(self, color="red", position=(0, 0)):
        self.color = color
        self.position = position
        self.updates = 0

    def update(self):
        self.updates += 1

    def refresh_seconds(self):
        """No special refresh rate."""
        return None

    def draw(self, draw):
        draw.rectangle((0, 0, self.size[0] - 1, self.size[1] - 1), fill=self.color)


class FakeScreen:
    """Remembers what is sent to it instead of talking to hardware."""

    def __init__(self):
        self.sent = []

    def show(self, image, x=0, y=0):
        self.sent.append((x, y, image.size))


def blank():
    return Image.new("RGB", (WIDTH, HEIGHT), "black")


class RenderTest(unittest.TestCase):
    """render(): from widgets to one full-screen picture."""

    def test_widgets_are_updated_and_placed(self):
        """Each widget is updated once and drawn at its own position."""
        widget = FakeWidget("red", position=(30, 40))
        image = daemon.render([widget], "black")
        self.assertEqual(widget.updates, 1)
        self.assertEqual(image.getpixel((30, 40)), (255, 0, 0))  # its corner
        self.assertEqual(image.getpixel((29, 40)), (0, 0, 0))  # just outside
        self.assertEqual(image.getpixel((50, 40)), (0, 0, 0))  # past its width

    def test_a_widget_reads_its_data_at_most_every_update_seconds(self):
        """A refresh sooner than update_seconds draws with the figures already read."""
        widget = FakeWidget("red")
        widget.update_seconds = 2.0
        with mock.patch.object(daemon.time, "monotonic", side_effect=[100.0, 101.0, 102.5]):
            for _ in range(3):
                daemon.render([widget], "black")
        # Read at 100.0, skipped at 101.0 (1 s later), read again at 102.5.
        self.assertEqual(widget.updates, 2)

    def test_a_skipped_update_still_draws_the_widget(self):
        """The widget stays on screen between two reads."""
        widget = FakeWidget("red")
        widget.update_seconds = 2.0
        with mock.patch.object(daemon.time, "monotonic", side_effect=[50.0, 50.5]):
            daemon.render([widget], "black")
            image = daemon.render([widget], "black")
        self.assertEqual(widget.updates, 1)
        self.assertEqual(image.getpixel((0, 0)), (255, 0, 0))

    def test_a_zero_update_seconds_reads_at_every_refresh(self):
        """Clocks and timers are read each time."""
        widget = FakeWidget("red")
        daemon.render([widget], "black")
        daemon.render([widget], "black")
        self.assertEqual(widget.updates, 2)

    def test_background_fills_the_rest(self):
        """Where there is no widget, the background shows."""
        image = daemon.render([], "#102030")
        self.assertEqual(image.getpixel((200, 200)), (16, 32, 48))


class RefreshTest(unittest.TestCase):
    """refresh(): what is sent to the screen after drawing the current page."""

    def make(self, count=2):
        """A dashboard of `count` pages, each with one red widget at (0, 0)."""
        widgets = [[FakeWidget("red")] for _ in range(count)]
        return daemon.Dashboard(widgets, PageSwitcher(count), "black")

    def test_nothing_is_sent_when_nothing_changed(self):
        """The slow serial link is not used when the picture is the same."""
        dashboard, screen = self.make(), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        daemon.refresh(screen, dashboard, previous)
        self.assertEqual(screen.sent, [])

    def test_only_the_changed_lines_are_sent(self):
        """A change sends the lines it touches only, at full width."""
        dashboard, screen = self.make(), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        dashboard.pages[0][0].color = "blue"
        image, shown = daemon.refresh(screen, dashboard, previous)
        self.assertEqual(shown, 0)
        self.assertEqual(screen.sent, [(0, 0, (WIDTH, 10))])  # full width, the widget's height

    def test_changing_page_sends_what_differs_on_the_whole_height(self):
        """After a page change the whole height is compared."""
        dashboard, screen = self.make(), FakeScreen()
        dashboard.pages[1][0].color = "blue"
        previous = daemon.render(dashboard.pages[0], "black")
        dashboard.switcher.next()
        image, shown = daemon.refresh(screen, dashboard, previous)
        self.assertEqual(shown, 1)
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))
        self.assertEqual(screen.sent, [(0, 0, (WIDTH, 10))])

    def test_a_page_change_catches_changes_outside_the_new_pages_widgets(self):
        """Areas the old page used must be redrawn even if the new page has no widget there."""
        # The old page had a widget lower on the screen: it must be erased even
        # though no widget of the new page is there.
        dashboard, screen = self.make(), FakeScreen()
        low = FakeWidget("red", position=(0, 200))
        previous = daemon.render([low], "black")
        dashboard.switcher.next()
        daemon.refresh(screen, dashboard, previous)
        self.assertTrue(any(y <= 200 < y + size[1] for _, y, size in screen.sent))

    def test_two_distant_changes_do_not_send_what_lies_between(self):
        """A change at the top and one at the bottom make two boxes, not one tall one."""
        top, bottom = FakeWidget("red", position=(0, 0)), FakeWidget("red", position=(0, 250))
        dashboard, screen = daemon.Dashboard([[top, bottom]], PageSwitcher(1), "black"), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        top.color = bottom.color = "blue"
        daemon.refresh(screen, dashboard, previous)
        # Each widget is 10 lines high here (see FakeWidget); nothing between is sent.
        self.assertEqual([(y, size[1]) for _, y, size in screen.sent], [(0, 10), (250, 10)])

    def test_full_sends_the_whole_screen(self):
        """The --full option always sends everything."""
        dashboard, screen = self.make(), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        daemon.refresh(screen, dashboard, previous, full=True)
        self.assertEqual(screen.sent, [(0, 0, (WIDTH, HEIGHT))])

    def test_only_the_current_page_is_updated(self):
        """Hidden pages do not read sensors."""
        dashboard = self.make()
        daemon.refresh(FakeScreen(), dashboard, blank())
        self.assertEqual([page[0].updates for page in dashboard.pages], [1, 0])


class StallLogTest(unittest.TestCase):
    """refresh() logs slow or failed sends, with the part of the picture concerned."""

    def setUp(self):
        """One red widget that turns blue, so that exactly one band is sent."""
        self.dashboard = daemon.Dashboard([[FakeWidget("red")]],
                                          PageSwitcher(1), "black")
        self.previous = daemon.render(self.dashboard.pages[0], "black")
        self.dashboard.pages[0][0].color = "blue"
        output = mock.patch("sys.stdout", io.StringIO())
        self.stdout = output.start()
        self.addCleanup(output.stop)

    def refresh_at(self, *clock, screen):
        """Run refresh() with time.monotonic() returning the given values, in order."""
        with mock.patch.object(daemon.time, "monotonic", side_effect=clock):
            return daemon.refresh(screen, self.dashboard, self.previous)

    def test_a_slow_send_is_logged_with_its_duration(self):
        """A send longer than SLOW_SECONDS is reported; the picture is still returned."""
        # drawing takes 0.1 s, the send 6 s.
        self.refresh_at(0.0, 0.1, 10.0, 16.0, screen=FakeScreen())
        self.assertIn("slow send: 6.0 s for box (0, 0, 480, 10) of page 1", self.stdout.getvalue())

    def test_a_fast_send_is_not_logged(self):
        """Normal sends (about 2.5 s for a full screen) leave the log quiet."""
        self.refresh_at(0.0, 0.1, 10.0, 12.5, screen=FakeScreen())
        self.assertEqual(self.stdout.getvalue(), "")

    def test_a_slow_drawing_is_logged(self):
        """A widget that takes too long to draw is reported before the send."""
        self.refresh_at(0.0, 7.0, 10.0, 10.5, screen=FakeScreen())
        self.assertIn("slow drawing: 7.0 s for page 1", self.stdout.getvalue())

    def test_a_failed_send_is_logged_then_raised(self):
        """The failure is re-raised for supervise(), after the box and the time are logged."""
        screen = mock.MagicMock()
        screen.show.side_effect = OSError("port closed")
        with self.assertRaises(OSError):
            self.refresh_at(0.0, 0.1, 10.0, 12.0, screen=screen)
        self.assertIn("send failed after 2.0 s, box (0, 0, 480, 10) of page 1: OSError: port closed",
                      self.stdout.getvalue())


class HotkeyBindingsTest(unittest.TestCase):
    """hotkey_bindings(): the shortcuts to listen for, and what they do."""

    def test_default_shortcuts_switch_pages(self):
        """The default next and previous shortcuts flip pages, with wrap-around."""
        settings, switcher = Config(pages=[Page("A"), Page("B"), Page("C")]), PageSwitcher(3)
        bindings = dict(daemon.hotkey_bindings(settings, switcher))
        bindings["ctrl+alt+right"]()
        self.assertEqual(switcher.index, 1)
        bindings["ctrl+alt+left"]()
        bindings["ctrl+alt+left"]()
        self.assertEqual(switcher.index, 2)  # wrapped around

    def test_a_page_shortcut_goes_straight_to_its_page(self):
        """Each page shortcut keeps its own page number."""
        # Each shortcut must keep its own page number (a classic closure trap).
        settings = Config(pages=[Page("A", hotkey="alt+1"), Page("B", hotkey="alt+2"),
                                 Page("C", hotkey="alt+3")])
        switcher = PageSwitcher(3)
        bindings = dict(daemon.hotkey_bindings(settings, switcher))
        bindings["alt+3"]()
        self.assertEqual(switcher.index, 2)
        bindings["alt+2"]()
        self.assertEqual(switcher.index, 1)

    def test_empty_shortcuts_are_not_bound(self):
        """An empty shortcut means none: nothing to register."""
        settings = Config(pages=[Page("A")], hotkeys={"next_page": "", "previous_page": ""})
        self.assertEqual(daemon.hotkey_bindings(settings, PageSwitcher(1)), [])


# run() loops until an error, by design. To test it, the wait between two turns is
# replaced by a function that raises StopRun: that ends the loop after the number of
# turns the test wants, with no real waiting.


class StopRun(Exception):
    """Raised by a fake wait() to leave run()'s endless loop."""


class RunTest(unittest.TestCase):
    """run(): open the screen, send the first picture, then refresh until it fails."""

    def setUp(self):
        """A dashboard of one fake page, a fake screen class and the daemon's options."""
        self.screen = mock.MagicMock()
        patcher = mock.patch.object(daemon, "Screen", return_value=self.screen)
        self.screen_class = patcher.start()
        self.addCleanup(patcher.stop)
        self.dashboard = daemon.Dashboard([[FakeWidget("red")]],
                                          PageSwitcher(1), "black")
        self.args = SimpleNamespace(port="COM9", brightness=40, interval=5.0, full=False)
        # run() logs "screen connected": keep that out of the test run's output.
        output = mock.patch("sys.stdout", io.StringIO())
        output.start()
        self.addCleanup(output.stop)

    def run_until(self, *waits):
        """Run with a wait() that returns the given values, then stops the loop."""
        with mock.patch.object(self.dashboard.switcher, "wait",
                               side_effect=[*waits, StopRun]) as wait:
            with self.assertRaises(StopRun):
                daemon.run(self.dashboard, self.args)
        return wait

    def test_the_screen_is_set_up_and_shown_whole_first(self):
        """Brightness is set, then the whole first picture is sent."""
        self.run_until()
        self.screen_class.assert_called_once_with("COM9")
        self.screen.set_brightness.assert_called_once_with(40)
        first = self.screen.show.call_args_list[0]
        self.assertEqual(first[0][0].size, (WIDTH, HEIGHT))

    def test_the_port_is_found_when_not_given(self):
        """Without --port the screen is looked for by its USB identifiers."""
        self.args.port = None
        with mock.patch.object(daemon, "find_port", return_value="COM3") as find:
            self.run_until()
        find.assert_called_once()
        self.screen_class.assert_called_once_with("COM3")

    def test_each_turn_waits_for_the_rest_of_the_interval(self):
        """The loop sleeps (at most) the refresh interval, ending early on a page change."""
        wait = self.run_until(False)
        timeouts = [call[0][0] for call in wait.call_args_list]
        self.assertTrue(all(0 <= timeout <= 5.0 for timeout in timeouts))
        self.assertEqual(len(timeouts), 2)

    def test_changes_are_sent_between_turns(self):
        """A widget that changes between two turns is sent again."""
        turns = []

        def wait(timeout):
            """The first sleep: the widget changes meanwhile. The second one ends the run."""
            turns.append(timeout)
            if len(turns) == 1:
                self.dashboard.pages[0][0].color = "blue"
                return False
            raise StopRun

        with mock.patch.object(self.dashboard.switcher, "wait", side_effect=wait):
            with self.assertRaises(StopRun):
                daemon.run(self.dashboard, self.args)
        self.assertEqual(self.screen.show.call_count, 2)  # the first picture, then the change

    def test_the_screen_is_always_closed(self):
        """Even on an error, the port is released so that it can be reopened."""
        self.run_until()
        self.screen.close.assert_called_once()


class MainTest(unittest.TestCase):
    """main(): the command line, the configuration and the retry loop."""

    CONFIG = (
        '<dashboard><pages><page name="A"><widget id="c" type="clock" x="0" y="0"/></page>'
        '<page name="B"><widget id="d" type="clock" x="0" y="0"/></page></pages>'
        "</dashboard>")

    def setUp(self):
        """A configuration file with two clock pages, and no real sleeping."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.config = self.directory / "config.xml"
        self.config.write_text(self.CONFIG, encoding="utf-8")
        patcher = mock.patch.object(daemon.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)
        # main() starts the desktop notice's thread unless told not to: a real one
        # would open a tkinter window during the tests.
        patcher = mock.patch("usb_dashboard.popup.CornerPopup")
        self.popup_class = patcher.start()
        self.addCleanup(patcher.stop)

    def run_main(self, *arguments):
        """Run main() with the given command-line arguments."""
        with mock.patch.object(sys, "argv", ["daemon", "--config", str(self.config), *arguments]):
            daemon.main()

    def test_preview_saves_a_picture_of_the_page(self):
        """--preview draws the page into an image file instead of using the screen."""
        out = self.directory / "page.png"
        self.run_main("--preview", str(out))
        with Image.open(out) as image:
            self.assertEqual(image.size, (WIDTH, HEIGHT))

    def test_preview_waits_for_the_data_to_arrive(self):
        """Rates need two samples, so the preview sleeps first."""
        self.run_main("--preview", str(self.directory / "page.png"))
        self.sleep.assert_called_once_with(3)

    def test_page_out_of_range_is_refused(self):
        """--page 3 with two pages stops with a clear message."""
        with self.assertRaisesRegex(SystemExit, "between 1 and 2"):
            self.run_main("--preview", str(self.directory / "x.png"), "--page", "3")

    def test_page_number_selects_the_page(self):
        """--page 2 previews the second page (it is a different widget object)."""
        with mock.patch.object(daemon, "render", wraps=daemon.render) as render:
            self.run_main("--preview", str(self.directory / "p.png"), "--page", "2")
        self.assertEqual(render.call_args[0][0][0].id, "d")

    def test_missing_configuration_stops_with_its_message(self):
        """A configuration file that does not exist is reported, not ignored."""
        self.config.unlink()
        with self.assertRaises(SystemExit):
            self.run_main("--preview", str(self.directory / "x.png"))

    def start_listener(self):
        """Patch the shortcut listener thread; return the mock class."""
        patcher = mock.patch("usb_dashboard.hotkey_listener.HotkeyListener")
        listener = patcher.start()
        self.addCleanup(patcher.stop)
        return listener

    def test_the_shortcut_listener_is_started(self):
        """Without --preview the global shortcuts are registered."""
        listener = self.start_listener()
        with mock.patch.object(daemon, "run", side_effect=KeyboardInterrupt):
            self.run_main()
        listener.return_value.start.assert_called_once()
        shortcuts = [text for text, _ in listener.call_args[0][0]]
        self.assertEqual(shortcuts, ["ctrl+alt+right", "ctrl+alt+left"])

    def test_no_listener_without_shortcuts(self):
        """With every shortcut empty there is nothing to listen for."""
        self.config.write_text(
            self.CONFIG.replace("</dashboard>",
                                '<hotkeys><hotkey action="next_page"></hotkey>'
                                '<hotkey action="previous_page"></hotkey></hotkeys></dashboard>'),
            encoding="utf-8")
        listener = self.start_listener()
        with mock.patch.object(daemon, "run", side_effect=KeyboardInterrupt):
            self.run_main()
        listener.return_value.start.assert_not_called()

    def test_a_screen_error_ends_the_program_with_no_retry(self):
        """--no-retry restores the old behaviour: the first screen error is fatal."""
        self.start_listener()
        with mock.patch.object(daemon, "run", side_effect=daemon.ScreenError("no screen")):
            with self.assertRaises(daemon.ScreenError):
                self.run_main("--no-retry")

    def test_screen_errors_are_retried_by_default(self):
        """A missing, busy or unplugged screen is retried after a pause, without any option."""
        self.start_listener()
        outcomes = [daemon.ScreenError("no screen"), daemon.SerialException("unplugged"),
                    KeyboardInterrupt]
        with mock.patch.object(daemon, "run", side_effect=outcomes) as run, \
                mock.patch("sys.stdout", io.StringIO()):
            self.run_main()
        self.assertEqual(run.call_count, 3)
        self.assertEqual(self.sleep.call_args_list, [mock.call(daemon.WAIT_SECONDS)] * 2)

    def test_the_desktop_notice_is_started_and_given_to_the_supervisor(self):
        """By default the notice window thread starts and supervise() gets an alert."""
        self.start_listener()
        with mock.patch.object(daemon, "supervise") as supervise:
            self.run_main()
        self.popup_class.return_value.start.assert_called_once()
        alert = supervise.call_args[0][2]
        self.assertIsInstance(alert, daemon.ConnectionAlert)
        self.assertIs(alert.popup, self.popup_class.return_value)

    def test_no_popup_turns_the_notice_off(self):
        """--no-popup starts no window and passes no alert."""
        self.start_listener()
        with mock.patch.object(daemon, "supervise") as supervise:
            self.run_main("--no-popup")
        self.popup_class.assert_not_called()
        self.assertIsNone(supervise.call_args[0][2])

    def test_preview_does_not_start_the_notice(self):
        """--preview only saves a picture: no window, no thread."""
        self.run_main("--preview", str(self.directory / "p.png"))
        self.popup_class.assert_not_called()

    def test_the_wait_option_is_still_accepted(self):
        """--wait is kept for the start-up task installed by older versions."""
        self.start_listener()
        with mock.patch.object(daemon, "run", side_effect=KeyboardInterrupt):
            self.run_main("--wait")


# The supervisor's whole point is to survive failures, so each kind of failure gets
# a test: a screen error, a Windows error, a bug, and the way each is reported.
# run() is replaced by a function that raises what the test wants, then Ctrl+C to end.


class SuperviseTest(unittest.TestCase):
    """supervise(): the daemon never gives up, and says what happens."""

    def setUp(self):
        """A dashboard, the daemon's options, no real sleeping and captured messages."""
        self.dashboard = daemon.Dashboard([[FakeWidget()]], PageSwitcher(1), "black")
        self.args = SimpleNamespace(no_retry=False)
        self.output = io.StringIO()
        for patcher in (mock.patch.object(daemon.time, "sleep"),
                        mock.patch("sys.stdout", self.output)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def supervise(self, *outcomes):
        """Run supervise() with run() giving these outcomes, then stop with Ctrl+C."""
        with mock.patch.object(daemon, "run",
                               side_effect=[*outcomes, KeyboardInterrupt]) as run:
            with self.assertRaises(KeyboardInterrupt):
                daemon.supervise(self.dashboard, self.args)
        return run

    def supervise_with(self, alert, *outcomes):
        """Like supervise(), with an alert; run() gives these outcomes then Ctrl+C."""
        with mock.patch.object(daemon, "run", side_effect=[*outcomes, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                daemon.supervise(self.dashboard, self.args, alert)

    def test_the_alert_is_raised_at_every_failed_attempt(self):
        """Even a repeated failure reaches the alert (it ignores repeats itself)."""
        alert = mock.MagicMock()
        self.supervise_with(alert, *[daemon.ScreenError("busy")] * 3)
        # Called with no argument: the error's message goes to the log, not to the notice.
        self.assertEqual(alert.lost.call_args_list, [mock.call()] * 3)
        self.assertIn("busy", self.output.getvalue())

    def test_the_alert_is_cleared_when_the_screen_connects(self):
        """A working connection removes the notice."""
        alert = mock.MagicMock()
        calls = []

        def fake(dashboard, args, on_connected=None):
            """First attempt fails; the second connects, then fails; the third ends the run."""
            calls.append(1)
            if len(calls) == 1:
                raise daemon.ScreenError("busy")
            if len(calls) == 2:
                on_connected()
                raise daemon.SerialException("write failed")
            raise KeyboardInterrupt

        with mock.patch.object(daemon, "run", side_effect=fake):
            with self.assertRaises(KeyboardInterrupt):
                daemon.supervise(self.dashboard, self.args, alert)
        # Order matters: lost, then restored, then lost again after the new failure.
        self.assertEqual([call[0] for call in alert.method_calls],
                         ["lost", "restored", "lost"])

    def test_a_bug_does_not_raise_the_alert(self):
        """Only the screen being unreachable is announced, not an unrelated error."""
        alert = mock.MagicMock()
        self.supervise_with(alert, ValueError("bug"))
        alert.lost.assert_not_called()

    def test_the_same_failure_is_logged_once(self):
        """A screen that stays unplugged for an hour must not fill the log."""
        self.supervise(*[daemon.ScreenError("busy")] * 5)
        self.assertEqual(self.output.getvalue().count("screen unavailable: busy"), 1)

    def test_a_different_failure_is_logged_again(self):
        """A change of message is news."""
        self.supervise(daemon.ScreenError("busy"), OSError("gone"))
        self.assertIn("busy", self.output.getvalue())
        self.assertIn("gone", self.output.getvalue())

    def test_a_failure_after_a_working_connection_is_logged_again(self):
        """Once the screen has worked, the same message is news again."""
        calls = []

        def fake(dashboard, args, on_connected=None):
            """First call fails; the second connects, then fails with the same message."""
            calls.append(1)
            if len(calls) == 1:
                raise daemon.SerialException("write failed")
            if len(calls) == 2:
                on_connected()
                raise daemon.SerialException("write failed")
            raise KeyboardInterrupt

        with mock.patch.object(daemon, "run", side_effect=fake):
            with self.assertRaises(KeyboardInterrupt):
                daemon.supervise(self.dashboard, self.args)
        self.assertEqual(self.output.getvalue().count("screen unavailable: write failed"), 2)

    def test_windows_errors_are_retried_too(self):
        """A vanished USB device can raise PermissionError rather than SerialException."""
        run = self.supervise(PermissionError("access denied"))
        self.assertEqual(run.call_count, 2)

    def test_a_bug_does_not_kill_the_daemon(self):
        """An unexpected error is logged with its traceback, then the daemon restarts."""
        run = self.supervise(ZeroDivisionError("oops"))
        self.assertEqual(run.call_count, 2)
        self.assertIn("unexpected error", self.output.getvalue())
        self.assertIn("ZeroDivisionError", self.output.getvalue())

    def test_it_pauses_between_attempts(self):
        """A failing screen is not hammered in a tight loop."""
        self.supervise(daemon.ScreenError("busy"), daemon.ScreenError("busy"))
        self.assertEqual(daemon.time.sleep.call_args_list, [mock.call(daemon.WAIT_SECONDS)] * 2)

    def test_no_retry_lets_every_kind_of_error_through(self):
        """--no-retry: screen errors, OS errors and bugs all propagate."""
        self.args.no_retry = True
        for error in (daemon.ScreenError("x"), OSError("x"), ValueError("x")):
            with mock.patch.object(daemon, "run", side_effect=error), \
                    self.assertRaises(type(error)):
                daemon.supervise(self.dashboard, self.args)


# These widgets fail on purpose, in update() or in draw(), to check that one broken
# widget leaves its area empty without disturbing the rest of the screen.
class BrokenWidget(FakeWidget):
    """A widget that fails when updated or drawn."""

    def __init__(self, where, widget_id="broken"):
        super().__init__("red", (0, 0))
        self.id = widget_id
        self.where = where

    def update(self):
        if self.where == "update":
            raise RuntimeError("sensor exploded")

    def draw(self, draw):
        if self.where == "draw":
            raise ValueError("cannot draw")
        super().draw(draw)


class WidgetFailureTest(unittest.TestCase):
    """render(): one failing widget must not take the others down."""

    def setUp(self):
        """Forget earlier reports and capture the messages."""
        daemon._reported_errors.clear()
        self.output = io.StringIO()
        patcher = mock.patch("sys.stdout", self.output)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_other_widgets_are_still_drawn(self):
        """A widget that fails in update() leaves an empty area; its neighbour is drawn."""
        healthy = FakeWidget("blue", position=(100, 0))
        image = daemon.render([BrokenWidget("update"), healthy], "black")
        self.assertEqual(image.getpixel((5, 5)), (0, 0, 0))  # the broken widget's area
        self.assertEqual(image.getpixel((105, 5)), (0, 0, 255))  # the healthy one

    def test_a_failure_while_drawing_is_survived_too(self):
        """A failure in draw() is handled like one in update()."""
        image = daemon.render([BrokenWidget("draw")], "black")
        self.assertEqual(image.getpixel((5, 5)), (0, 0, 0))

    def test_the_failure_is_reported_once(self):
        """A widget that fails at every refresh must not flood the log."""
        broken = BrokenWidget("update")
        for _ in range(3):
            daemon.render([broken], "black")
        self.assertEqual(self.output.getvalue().count("sensor exploded"), 1)

    def test_the_report_names_the_widget_and_the_error(self):
        """The message says which widget failed, and why."""
        daemon.render([BrokenWidget("draw", "weather2")], "black")
        self.assertIn("'weather2'", self.output.getvalue())
        self.assertIn("ValueError: cannot draw", self.output.getvalue())

    def test_a_new_kind_of_failure_is_reported_again(self):
        """A different error from the same widget is news."""
        broken = BrokenWidget("update")
        daemon.render([broken], "black")
        broken.where = "draw"
        daemon.render([broken], "black")
        self.assertIn("sensor exploded", self.output.getvalue())
        self.assertIn("cannot draw", self.output.getvalue())


class RunAnnouncesTest(unittest.TestCase):
    """run() tells the supervisor, and the log, when the screen works."""

    def test_connection_is_announced_after_the_first_picture(self):
        """on_connected is called once, after the first picture went through."""
        screen = mock.MagicMock()
        dashboard = daemon.Dashboard([[FakeWidget()]], PageSwitcher(1), "black")
        args = SimpleNamespace(port="COM7", brightness=50, interval=5.0, full=False)
        calls, output = [], io.StringIO()
        with mock.patch.object(daemon, "Screen", return_value=screen), \
                mock.patch("sys.stdout", output), \
                mock.patch.object(dashboard.switcher, "wait", side_effect=StopRun):
            with self.assertRaises(StopRun):
                daemon.run(dashboard, args, on_connected=lambda: calls.append(screen.show.call_count))
        self.assertEqual(calls, [1])  # called after exactly one picture was sent
        self.assertIn("screen connected on COM7", output.getvalue())


class LogOptionTest(unittest.TestCase):
    """--log: for the start-up task, which has no console to print to."""

    def test_messages_go_to_the_log_file(self):
        """With --log, output (and errors) are appended to the file."""
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.xml"
            config_file.write_text(MainTest.CONFIG, encoding="utf-8")
            log = Path(directory) / "logs" / "daemon.log"
            # Restore the real streams afterwards: main() replaces them.
            with mock.patch.object(sys, "stdout", sys.stdout), \
                    mock.patch.object(sys, "stderr", sys.stderr), \
                    mock.patch.object(daemon.time, "sleep"), \
                    mock.patch.object(sys, "argv", ["daemon", "--config", str(config_file),
                                                    "--preview", str(Path(directory) / "p.png"),
                                                    "--log", str(log)]):
                daemon.main()
                sys.stdout.close()
            self.assertIn("dashboard starting", log.read_text(encoding="utf-8"))




# A page's refresh rate is the shortest one any of its widgets asks for. These
# widgets ask for a rate of our choosing, which is all that is needed to test the
# rule, without involving a real timer.
class TimedWidget(FakeWidget):
    """A widget that asks for a given refresh rate."""

    def __init__(self, seconds):
        super().__init__()
        self.seconds = seconds

    def refresh_seconds(self):
        """The rate this widget wants."""
        return self.seconds


class PageIntervalTest(unittest.TestCase):
    """page_interval(): how long to wait before the next refresh."""

    def test_the_default_without_requests(self):
        """Ordinary widgets leave the daemon's interval alone."""
        self.assertEqual(daemon.page_interval([FakeWidget()], 5.0), 5.0)

    def test_a_widget_can_ask_for_faster_refreshes(self):
        """A running timer wants one refresh a second."""
        self.assertEqual(daemon.page_interval([FakeWidget(), TimedWidget(1.0)], 5.0), 1.0)

    def test_the_shortest_request_wins(self):
        """With several requests, the fastest one is used."""
        widgets = [TimedWidget(2.0), TimedWidget(0.5), TimedWidget(None)]
        self.assertEqual(daemon.page_interval(widgets, 5.0), 0.5)

    def test_a_slow_request_never_slows_the_dashboard_down(self):
        """A widget cannot make the refresh slower than the daemon's interval."""
        self.assertEqual(daemon.page_interval([TimedWidget(30.0)], 5.0), 5.0)

    def test_no_widgets(self):
        """An empty page uses the default."""
        self.assertEqual(daemon.page_interval([], 5.0), 5.0)

    def test_run_waits_the_page_interval(self):
        """The loop sleeps the shorter time the page asks for."""
        screen = mock.MagicMock()
        dashboard = daemon.Dashboard([[TimedWidget(1.0)]], PageSwitcher(1), "black")
        args = SimpleNamespace(port="COM9", brightness=50, interval=5.0, full=False)
        with mock.patch.object(daemon, "Screen", return_value=screen), \
                mock.patch("sys.stdout", io.StringIO()), \
                mock.patch.object(dashboard.switcher, "wait", side_effect=StopRun) as wait:
            with self.assertRaises(StopRun):
                daemon.run(dashboard, args)
        self.assertLessEqual(wait.call_args[0][0], 1.0)


# The sampler thread and the NVIDIA reader are both replaced: what is tested is the
# decision (start a sampler only if a graph exists, add a GPU source only if a card
# is there), not the threads or the driver.


class StartHistoryTest(unittest.TestCase):
    """start_history(): record figures only when a graph needs them."""

    def settings(self, *kinds):
        """A configuration with one widget of each given kind, on separate pages."""
        return Config(pages=[Page(f"p{i}", [WidgetConfig("w", kind, 0, 0)])
                             for i, kind in enumerate(kinds)])

    def test_no_graph_no_thread(self):
        """Without a graph there is nothing to record."""
        with mock.patch.object(daemon.history, "Sampler") as sampler:
            self.assertIsNone(daemon.start_history(self.settings("clock", "ram")))
        sampler.assert_not_called()

    def test_a_graph_on_any_page_starts_the_sampler(self):
        """A graph on the second page counts: it records while the first is shown."""
        with mock.patch.object(daemon.history, "default_sources", return_value={"cpu": lambda: 1}), \
                mock.patch.object(daemon.history, "Sampler") as sampler, \
                mock.patch("usb_dashboard.sensors.NvidiaGpu", side_effect=OSError):
            result = daemon.start_history(self.settings("clock", "graph"))
        sampler.return_value.start.assert_called_once()
        self.assertIs(result, sampler.return_value)

    def test_the_gpu_source_is_added_with_an_nvidia_card(self):
        """With a driver, a GPU source reads the card's usage."""
        card = mock.Mock()
        card.read.return_value = (37.0, 1500.0, 50.0)
        with mock.patch.object(daemon.history, "default_sources", return_value={}), \
                mock.patch.object(daemon.history, "Sampler") as sampler, \
                mock.patch("usb_dashboard.sensors.NvidiaGpu", return_value=card):
            daemon.start_history(self.settings("graph"))
        sources = sampler.call_args[0][0]
        self.assertEqual(sources["gpu"](), 37.0)

    def test_without_an_nvidia_card_there_is_no_gpu_source(self):
        """No driver: the GPU graph stays empty, the others work."""
        with mock.patch.object(daemon.history, "default_sources", return_value={}), \
                mock.patch.object(daemon.history, "Sampler") as sampler, \
                mock.patch("usb_dashboard.sensors.NvidiaGpu", side_effect=OSError):
            daemon.start_history(self.settings("graph"))
        self.assertNotIn("gpu", sampler.call_args[0][0])


class TimerShortcutsTest(unittest.TestCase):
    """The timer actions are bound like the page ones."""

    def test_the_timer_shortcuts_call_the_timer_functions(self):
        """A configured shortcut starts/pauses or resets every timer."""
        from usb_dashboard.widgets import timer
        settings = Config(hotkeys={"next_page": "", "previous_page": "",
                                   "timer_toggle": "ctrl+alt+t", "timer_reset": "ctrl+alt+r"})
        bindings = dict(daemon.hotkey_bindings(settings, PageSwitcher(1)))
        self.assertEqual(set(bindings), {"ctrl+alt+t", "ctrl+alt+r"})
        self.assertIs(bindings["ctrl+alt+t"], timer.toggle_all)
        self.assertIs(bindings["ctrl+alt+r"], timer.reset_all)

    def test_every_configurable_action_does_something(self):
        """An action offered by the editor but not bound would be a silent trap."""
        from usb_dashboard.widgets import timer
        # A distinct shortcut for every action of the configuration.
        shortcuts = {action: f"ctrl+alt+f{number}"
                     for number, action in enumerate(config.HOTKEY_ACTIONS, start=1)}
        bindings = dict(daemon.hotkey_bindings(Config(hotkeys=shortcuts), PageSwitcher(1)))
        self.assertEqual(set(bindings), set(shortcuts.values()))
        self.assertIs(bindings[shortcuts["timer_pause"]], timer.pause_all)
        self.assertIs(bindings[shortcuts["timer_resume"]], timer.resume_all)
        self.assertIs(bindings[shortcuts["timer_more_minutes"]], timer.more_minutes_all)
        self.assertIs(bindings[shortcuts["timer_fewer_minutes"]], timer.fewer_minutes_all)

    def test_timer_shortcuts_are_off_by_default(self):
        """Not everybody has a timer, and a default combination could clash."""
        bindings = daemon.hotkey_bindings(Config(), PageSwitcher(1))
        self.assertEqual([text for text, _ in bindings], ["ctrl+alt+right", "ctrl+alt+left"])


if __name__ == "__main__":
    unittest.main()
