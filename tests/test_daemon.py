"""Tests of the daemon's logic, with fake widgets and a fake screen."""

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

    def __init__(self, color="red", position=(0, 0)):
        self.color = color
        self.position = position
        self.updates = 0

    def update(self):
        self.updates += 1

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

    def test_background_fills_the_rest(self):
        """Where there is no widget, the background shows."""
        image = daemon.render([], "#102030")
        self.assertEqual(image.getpixel((200, 200)), (16, 32, 48))


class RefreshTest(unittest.TestCase):
    """refresh(): what is sent to the screen after drawing the current page."""

    def make(self, count=2):
        """A dashboard of `count` pages, each with one red widget at (0, 0)."""
        widgets = [[FakeWidget("red")] for _ in range(count)]
        return daemon.Dashboard(widgets, [[(0, 10)] for _ in range(count)],
                                PageSwitcher(count), "black")

    def test_nothing_is_sent_when_nothing_changed(self):
        """The slow serial link is not used when the picture is the same."""
        dashboard, screen = self.make(), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        daemon.refresh(screen, dashboard, previous, 0)
        self.assertEqual(screen.sent, [])

    def test_only_the_changed_band_is_sent(self):
        """A change in one band sends that band only, at full width."""
        dashboard, screen = self.make(), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        dashboard.pages[0][0].color = "blue"
        image, shown = daemon.refresh(screen, dashboard, previous, 0)
        self.assertEqual(shown, 0)
        self.assertEqual(screen.sent, [(0, 0, (WIDTH, 10))])  # full width, band height

    def test_changing_page_sends_what_differs_on_the_whole_height(self):
        """After a page change the whole height is compared."""
        dashboard, screen = self.make(), FakeScreen()
        dashboard.pages[1][0].color = "blue"
        previous = daemon.render(dashboard.pages[0], "black")
        dashboard.switcher.next()
        image, shown = daemon.refresh(screen, dashboard, previous, 0)
        self.assertEqual(shown, 1)
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))
        self.assertEqual(screen.sent, [(0, 0, (WIDTH, 10))])

    def test_a_page_change_catches_changes_outside_the_new_pages_bands(self):
        """Areas the old page used must be redrawn even if the new page has no widget there."""
        # The old page had a widget lower on the screen: it must be erased even
        # though the new page's bands do not cover that area.
        dashboard, screen = self.make(), FakeScreen()
        low = FakeWidget("red", position=(0, 200))
        previous = daemon.render([low], "black")
        dashboard.switcher.next()
        daemon.refresh(screen, dashboard, previous, 0)
        self.assertTrue(any(y <= 200 < y + size[1] for _, y, size in screen.sent))

    def test_full_sends_the_whole_screen(self):
        """The --full option always sends everything."""
        dashboard, screen = self.make(), FakeScreen()
        previous = daemon.render(dashboard.pages[0], "black")
        daemon.refresh(screen, dashboard, previous, 0, full=True)
        self.assertEqual(screen.sent, [(0, 0, (WIDTH, HEIGHT))])

    def test_only_the_current_page_is_updated(self):
        """Hidden pages do not read sensors."""
        dashboard = self.make()
        daemon.refresh(FakeScreen(), dashboard, blank(), 0)
        self.assertEqual([page[0].updates for page in dashboard.pages], [1, 0])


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


class ConfigIntegrationTest(unittest.TestCase):
    def test_bands_follow_each_pages_layout(self):
        """Each page has its own bands, from its own widgets."""
        settings = Config(pages=[
            Page("Top", [WidgetConfig("a", "ram", 0, 0)]),
            Page("Bottom", [WidgetConfig("b", "ram", 0, 200)]),
        ])
        from usb_dashboard import layout
        self.assertEqual([layout.bands(page.boxes()) for page in settings.pages],
                         [[(0, 53)], [(200, 253)]])
        self.assertIsNotNone(config)  # the module under test imports it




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
        self.dashboard = daemon.Dashboard([[FakeWidget("red")]], [[(0, 10)]],
                                          PageSwitcher(1), "black")
        self.args = SimpleNamespace(port="COM9", brightness=40, interval=5.0, full=False)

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

    def test_a_screen_error_ends_the_program_without_wait(self):
        """Without --wait the first screen error is fatal."""
        self.start_listener()
        with mock.patch.object(daemon, "run", side_effect=daemon.ScreenError("no screen")):
            with self.assertRaises(daemon.ScreenError):
                self.run_main()

    def test_wait_retries_until_the_screen_is_there(self):
        """With --wait a missing screen is retried after a pause."""
        self.start_listener()
        outcomes = [daemon.ScreenError("no screen"), daemon.SerialException("unplugged"),
                    KeyboardInterrupt]
        with mock.patch.object(daemon, "run", side_effect=outcomes) as run:
            self.run_main("--wait")
        self.assertEqual(run.call_count, 3)
        self.assertEqual(self.sleep.call_args_list,
                         [mock.call(daemon.WAIT_SECONDS)] * 2)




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


if __name__ == "__main__":
    unittest.main()
