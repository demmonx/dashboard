"""Tests of the graph, top processes and timer widgets (fake sensors, fake clock)."""

import gc
import threading
import types
import unittest
from unittest import mock

from usb_dashboard import catalog
from usb_dashboard.api import history
from usb_dashboard.utils import drawing
from usb_dashboard.widgets import base, graph, processes, timer

from tests.usb.test_widgets import FakeService, options, paint, pixel, served
from usb_dashboard import palette
from usb_dashboard.api import metrics_client


class FormatSizeTest(unittest.TestCase):
    """drawing.format_size(): amounts of memory."""

    def test_units(self):
        """Powers of 1024, with one decimal while it adds information."""
        self.assertEqual(drawing.format_size(512), "512 B")
        self.assertEqual(drawing.format_size(2048), "2.0 KB")
        self.assertEqual(drawing.format_size(5 * 1024 ** 2), "5.0 MB")
        self.assertEqual(drawing.format_size(1.5 * 1024 ** 3), "1.5 GB")
        self.assertEqual(drawing.format_size(200 * 1024 ** 2), "200 MB")


# The curve is computed from numbers to pixels by a pure function, because that is
# where the arithmetic (and the off-by-one mistakes) are. The widget's own tests then
# only check that it calls it with the right figures and draws the result.


class PlotPointsTest(unittest.TestCase):
    """graph.plot_points(): from values to pixel coordinates."""

    def test_the_newest_value_is_at_the_right_edge(self):
        """Time flows to the right: the last point is on the rectangle's right edge."""
        points = graph.plot_points([0, 50, 100], left=10, top=20, width=30, height=11, maximum=100)
        self.assertEqual(points[-1][0], 39)
        self.assertEqual(len(points), 3)

    def test_few_values_cover_only_the_right_part(self):
        """With less history than pixels, the curve starts part-way: the past is empty."""
        points = graph.plot_points([1, 2], left=0, top=0, width=100, height=10, maximum=10)
        self.assertEqual([x for x, _ in points], [98, 99])

    def test_zero_is_the_bottom_and_the_maximum_the_top(self):
        """A value of 0 is on the baseline, the maximum on the top line."""
        points = graph.plot_points([0, 100], left=0, top=5, width=2, height=11, maximum=100)
        self.assertEqual(points, [(0, 15), (1, 5)])

    def test_values_outside_the_range_are_clamped(self):
        """A value above the maximum (or below zero) stays inside the rectangle."""
        points = graph.plot_points([500, -5], left=0, top=0, width=2, height=11, maximum=100)
        self.assertEqual(points, [(0, 0), (1, 10)])

    def test_many_values_are_reduced_to_one_per_pixel(self):
        """More values than pixels: one point per column at most."""
        points = graph.plot_points(list(range(1000)), left=0, top=0, width=50, height=10, maximum=1000)
        self.assertEqual(len(points), 50)

    def test_no_values_no_points(self):
        """An empty series (or a zero maximum) draws nothing."""
        self.assertEqual(graph.plot_points([], 0, 0, 10, 10, 100), [])
        self.assertEqual(graph.plot_points([1], 0, 0, 10, 10, 0), [])


class GraphTest(unittest.TestCase):
    """The history graph widget."""

    def setUp(self):
        """Record into a private history, which the fake service gives the graphs."""
        self.history = history.History()
        patcher = mock.patch.object(metrics_client, "default",
                                    return_value=FakeService(store=self.history))
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, **changes):
        """A graph of CPU over the last 10 minutes, unless changed, already updated."""
        widget = graph.Graph(options("graph", **changes))
        widget.update()
        return widget

    def test_reads_the_recorded_values(self):
        """The widget draws what the sampler recorded."""
        for value in (10.0, 20.0):
            self.history.record("cpu", value)
        self.assertEqual(self.make().values(), [10.0, 20.0])

    def test_the_window_comes_from_the_option(self):
        """The number of minutes is the window asked of the history."""
        widget = self.make(minutes="3")
        self.assertEqual(widget.seconds, 180)

    def test_draws_title_and_latest_value_for_a_percentage(self):
        """A percentage metric: the title, the window and the latest value."""
        self.history.record("cpu", 42.0)
        _, texts = paint(self.make())
        self.assertEqual(texts[:2], ["CPU · 10 MIN", "42%"])

    def test_the_curve_is_drawn_in_the_accent_colour(self):
        """Two or more values make a visible curve."""
        for value in (0.0, 100.0, 50.0):
            self.history.record("cpu", value)
        image, _ = paint(self.make())
        colors = {image.getpixel((x, y)) for x in range(image.width) for y in range(image.height)}
        self.assertIn(pixel(palette.ACCENT), colors)

    def test_an_empty_history_says_so(self):
        """Before the first sample the graph explains itself."""
        _, texts = paint(self.make())
        self.assertIn("collecting data…", texts)
        self.assertEqual(texts[1], "—")

    def test_a_rate_is_scaled_to_its_own_peak(self):
        """Network graphs show their maximum, since a rate has no natural top."""
        for value in (1_000_000.0, 3_000_000.0):
            self.history.record("net_down", value)
        _, texts = paint(self.make(metric="net_down"))
        self.assertEqual(texts[:2], ["DOWNLOAD · 10 MIN", "3.0 MB/s"])
        self.assertIn("max 3.0 MB/s", texts)

    def test_a_quiet_network_does_not_fill_the_graph(self):
        """A few bytes per second must not be magnified to the full height."""
        self.history.record("net_up", 5.0)
        self.history.record("net_up", 8.0)
        _, texts = paint(self.make(metric="net_up"))
        self.assertIn(f"max {drawing.format_rate(graph.MIN_RATE_SCALE)}", texts)

    def test_every_metric_has_a_title(self):
        """Each metric the catalog offers can be drawn."""
        metrics = next(o for o in catalog.TYPES["graph"].options if o.name == "metric").choices
        self.assertEqual(set(metrics), set(graph.TITLES))
        for metric in metrics:
            self.history.record(metric, 1.0)
            self.assertTrue(paint(self.make(metric=metric))[1])


class ProcessesWidgetTest(unittest.TestCase):
    """The top processes widget, fed by the rankings of the metrics service."""

    def make(self, rows, **changes):
        """A widget whose service ranks the given (name, value) rows, already updated."""
        widget = processes.Processes(options("processes", **changes))
        with served(metrics={"processes": {"cpu": rows, "memory": rows}}):
            widget.update()
        return widget

    def test_draws_a_row_per_program(self):
        """The title, then each program's name and share."""
        widget = self.make([("chrome", 25.0), ("game", 10.0)])
        self.assertEqual(paint(widget)[1], ["TOP CPU", "chrome", "25%", "game", "10%"])

    def test_memory_rows_show_sizes(self):
        """Sorted by memory, the figures are sizes."""
        widget = self.make([("chrome", 2 * 1024 ** 3)], sort_by="memory")
        self.assertEqual(paint(widget)[1], ["TOP MEMORY", "chrome", "2.0 GB"])

    def test_rows_are_limited_by_the_option(self):
        """Only `count` programs are shown."""
        widget = self.make([(f"p{i}", float(i)) for i in range(1, 6)], count="2")
        self.assertEqual(len(widget.rows), 2)

    def test_the_ranking_of_the_sort_option_is_used(self):
        """The widget takes the ranking that its sort option names."""
        ranking = {"cpu": [("a", 1.0)], "memory": [("b", 2.0)]}
        with served(metrics={"processes": ranking}):
            widget = processes.Processes(options("processes", sort_by="memory"))
            widget.update()
        self.assertEqual(widget.rows, [("b", 2.0)])

    def test_before_the_first_update_it_says_so(self):
        """No rows yet: a hint instead of an empty card."""
        widget = processes.Processes(options("processes"))
        self.assertIn("reading processes…", paint(widget)[1])

    def test_no_service_means_no_rows(self):
        """An unreachable service gives an empty list, not an error."""
        widget = processes.Processes(options("processes"))
        with served():
            widget.update()
        self.assertEqual(widget.rows, [])

    def test_all_idle_machine_does_not_divide_by_zero(self):
        """If every value is zero the bars are empty, not an error."""
        widget = self.make([("a", 0.0)])
        self.assertEqual(paint(widget)[1][1:], ["a", "0%"])


# Timers are tested on a clock the test moves by hand: real time would make the tests
# slow (a countdown lasts minutes) and flaky (a loaded machine delays a sleep).
class FakeClock:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class StopwatchTest(unittest.TestCase):
    """timer.Stopwatch: elapsed time with start, pause and reset."""

    def setUp(self):
        """A stopwatch on a hand-made clock."""
        self.clock = FakeClock()
        self.watch = timer.Stopwatch(self.clock)

    def test_starts_stopped_at_zero(self):
        """Nothing runs before the first toggle."""
        self.assertFalse(self.watch.running)
        self.assertEqual(self.watch.elapsed(), 0.0)

    def test_counts_while_running(self):
        """Time flows after a toggle."""
        self.watch.toggle()
        self.clock.now += 7
        self.assertTrue(self.watch.running)
        self.assertEqual(self.watch.elapsed(), 7.0)

    def test_pausing_freezes_the_time_and_resuming_continues(self):
        """Pause keeps what was counted; resume adds to it."""
        self.watch.toggle()
        self.clock.now += 5
        self.watch.toggle()
        self.clock.now += 100  # time passes while paused: not counted
        self.assertEqual(self.watch.elapsed(), 5.0)
        self.watch.toggle()
        self.clock.now += 2
        self.assertEqual(self.watch.elapsed(), 7.0)

    def test_pause_stops_the_time_and_never_starts_it(self):
        """pause() only pauses: on a stopped watch it does nothing."""
        self.watch.pause()
        self.assertFalse(self.watch.running)
        self.watch.toggle()
        self.clock.now += 4
        self.watch.pause()
        self.clock.now += 100  # not counted
        self.assertEqual((self.watch.running, self.watch.elapsed()), (False, 4.0))

    def test_resume_continues_and_never_pauses(self):
        """resume() only starts: on a running watch it changes nothing."""
        self.watch.resume()
        self.clock.now += 3
        self.watch.resume()  # already running: must not restart the run
        self.assertEqual((self.watch.running, self.watch.elapsed()), (True, 3.0))
        self.watch.pause()
        self.watch.resume()
        self.clock.now += 2
        self.assertEqual(self.watch.elapsed(), 5.0)

    def test_reset_goes_back_to_zero_and_stops(self):
        """Reset clears everything, even while running."""
        self.watch.toggle()
        self.clock.now += 9
        self.watch.reset()
        self.assertEqual((self.watch.running, self.watch.elapsed()), (False, 0.0))


class FormatClockTest(unittest.TestCase):
    """timer.format_clock()."""

    def test_minutes_and_seconds(self):
        """Under an hour: MM:SS."""
        self.assertEqual(timer.format_clock(0), "00:00")
        self.assertEqual(timer.format_clock(65), "01:05")
        self.assertEqual(timer.format_clock(25 * 60), "25:00")

    def test_hours(self):
        """From an hour: H:MM:SS."""
        self.assertEqual(timer.format_clock(3600), "1:00:00")
        self.assertEqual(timer.format_clock(3 * 3600 + 61), "3:01:01")


class TimerTest(unittest.TestCase):
    """The timer widget, on a hand-made clock and a fake beep."""

    def setUp(self):
        """No real beep in the tests."""
        self.clock = FakeClock()
        patcher = mock.patch.object(timer, "winsound")
        self.winsound = patcher.start()
        self.addCleanup(patcher.stop)
        # The ring runs in a thread and sleeps between beeps: in the tests the thread
        # runs its function at once, and nobody waits.
        for patcher in (mock.patch.object(timer, "run_in_thread", lambda function: function()),
                        mock.patch.object(timer.time, "sleep")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def make(self, **changes):
        """A 2-minute countdown (or what the changes say)."""
        values = {"minutes": "2", "mode": "countdown", "label": "Tea", **changes}
        return timer.Timer(options("timer", **values), clock=self.clock)

    def test_a_new_countdown_shows_its_full_time_and_is_ready(self):
        """Before starting: the whole duration, state READY."""
        widget = self.make()
        self.assertEqual(widget.display_time(), "02:00")
        self.assertEqual(widget.status()[0], "READY")

    def test_running_counts_down_and_asks_for_one_refresh_a_second(self):
        """While running, the time decreases and the daemon is asked for 1 s refreshes."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 30
        self.assertEqual(widget.display_time(), "01:30")
        self.assertEqual(widget.status()[0], "RUNNING")
        self.assertEqual(widget.refresh_seconds(), 1.0)

    def test_it_does_not_ask_for_fast_refreshes_when_idle(self):
        """A stopped timer needs no special refresh rate."""
        self.assertIsNone(self.make().refresh_seconds())

    def test_the_countdown_rounds_up(self):
        """00:00 only appears when the time is really over."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 119.4
        self.assertEqual(widget.display_time(), "00:01")

    def test_pause_and_resume(self):
        """Pausing shows PAUSED and keeps the time."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 10
        widget.toggle()
        self.assertEqual(widget.status()[0], "PAUSED")
        self.assertEqual(widget.display_time(), "01:50")

    def test_the_end_beeps_once_and_stops_the_clock(self):
        """At zero: one beep, the state is DONE, the time stays at zero."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 121
        widget.update()
        widget.update()  # a second refresh must not ring again
        # The default ring: 3 beeps of 2 seconds (2000 ms).
        self.assertEqual(self.winsound.Beep.call_args_list, [mock.call(880, 2000)] * 3)
        self.assertEqual((widget.status()[0], widget.display_time()), ("DONE", "00:00"))
        self.assertFalse(widget.watch.running)
        self.assertIsNone(widget.refresh_seconds())

    def test_the_number_and_length_of_the_beeps_are_set_by_options(self):
        """beep_count beeps of beep_seconds each, with a silence between them."""
        widget = self.make(beep_count="2", beep_seconds="5")
        widget.toggle()
        self.clock.now += 130
        widget.update()
        self.assertEqual(self.winsound.Beep.call_args_list, [mock.call(880, 5000)] * 2)
        # One gap, between the two beeps: none after the last.
        timer.time.sleep.assert_called_once_with(timer.BEEP_GAP)

    def test_resetting_silences_a_ring_in_progress(self):
        """Reset stops the remaining beeps."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 130
        # Reset as soon as the first beep has played.
        self.winsound.Beep.side_effect = lambda *_: widget.reset()
        widget.update()
        self.assertEqual(self.winsound.Beep.call_count, 1)

    def test_no_beep_when_turned_off(self):
        """The beep option can be disabled."""
        widget = self.make(beep=False)
        widget.toggle()
        self.clock.now += 130
        widget.update()
        self.winsound.Beep.assert_not_called()

    def test_a_missing_sound_device_is_survived(self):
        """winsound can fail without a sound card: the timer still finishes."""
        self.winsound.Beep.side_effect = RuntimeError("no sound")
        widget = self.make()
        widget.toggle()
        self.clock.now += 130
        widget.update()
        self.assertEqual(widget.status()[0], "DONE")

    def test_toggling_a_finished_countdown_starts_a_new_one(self):
        """After DONE, the start shortcut begins again from the full time."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 130
        widget.update()
        widget.toggle()
        self.assertEqual(widget.display_time(), "02:00")
        self.assertTrue(widget.watch.running)

    def test_reset_returns_to_ready(self):
        """Reset stops, restores the time and allows a new beep."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 50
        widget.reset()
        self.assertEqual((widget.display_time(), widget.status()[0]), ("02:00", "READY"))

    def test_a_stopwatch_counts_up_and_never_finishes(self):
        """In stopwatch mode the time grows and there is no DONE."""
        widget = self.make(mode="stopwatch")
        widget.toggle()
        self.clock.now += 3725
        widget.update()
        self.assertEqual(widget.display_time(), "1:02:05")
        self.assertFalse(widget.finished())
        self.assertEqual(widget.status()[0], "RUNNING")

    def test_draws_label_mode_time_and_state(self):
        """The card shows the label, the mode, the time and the state."""
        _, texts = paint(self.make())
        self.assertEqual(texts, ["TEA", "COUNTDOWN", "02:00", "READY"])

    def test_an_empty_label_falls_back_on_timer(self):
        """A blank label does not leave an empty title."""
        self.assertEqual(paint(self.make(label="  "))[1][0], "TIMER")

    def test_the_digits_turn_red_at_the_end(self):
        """DONE is visible from afar: red digits."""
        widget = self.make()
        widget.toggle()
        self.clock.now += 130
        widget.update()
        image, _ = paint(widget)
        colors = {image.getpixel((x, y)) for x in range(image.width) for y in range(image.height)}
        self.assertIn(pixel(palette.ERROR), colors)

    def test_shortcuts_reach_every_timer(self):
        """toggle_all and reset_all act on all the live timers."""
        first, second = self.make(), self.make()
        timer.toggle_all()
        self.assertTrue(first.watch.running and second.watch.running)
        timer.reset_all()
        self.assertFalse(first.watch.running or second.watch.running)

    # The next tests cover the keys that were added to the single start/pause key:
    # pause, resume, and a longer or shorter countdown. The point of separate pause and
    # resume keys is that pressing one twice is harmless (a macro pad or a controller
    # button cannot know the timer's state), so most of these tests press keys twice.
    # The countdown's length can change while it runs, which touches the three things
    # that depend on it: the time shown, the DONE state and the one-time beep.

    def test_pause_and_resume_are_separate_actions(self):
        """Pause never starts a timer, resume never pauses one."""
        widget = self.make()
        widget.pause()
        self.assertEqual(widget.status()[0], "READY")
        widget.resume()
        self.clock.now += 10
        widget.resume()  # a second resume must not restart or pause it
        self.assertEqual((widget.status()[0], widget.display_time()), ("RUNNING", "01:50"))
        widget.pause()
        widget.pause()
        self.clock.now += 50
        self.assertEqual((widget.status()[0], widget.display_time()), ("PAUSED", "01:50"))
        widget.resume()
        self.clock.now += 10
        self.assertEqual(widget.display_time(), "01:40")

    def test_resuming_a_finished_countdown_starts_a_new_one(self):
        """Like the start key: after DONE, resume begins again from the full time."""
        widget = self.make()
        widget.resume()
        self.clock.now += 130
        widget.update()
        widget.resume()
        self.assertEqual((widget.status()[0], widget.display_time()), ("RUNNING", "02:00"))

    def test_more_minutes_lengthens_a_running_countdown(self):
        """The time left grows by a minute, and the countdown keeps running."""
        widget = self.make()
        widget.resume()
        self.clock.now += 30
        widget.adjust_minutes(1)
        self.assertEqual((widget.display_time(), widget.status()[0]), ("02:30", "RUNNING"))

    def test_fewer_minutes_shortens_a_countdown(self):
        """The time left shrinks by a minute."""
        widget = self.make(minutes="5")
        widget.adjust_minutes(-1)
        self.assertEqual(widget.display_time(), "04:00")

    def test_the_minutes_stay_within_the_limits(self):
        """Never under one minute, never over ten hours: the limits of the option."""
        widget = self.make(minutes="1")
        widget.adjust_minutes(-1)
        self.assertEqual(widget.display_time(), "01:00")
        widget = self.make(minutes="600")
        widget.adjust_minutes(1)
        self.assertEqual(widget.display_time(), "10:00:00")

    def test_a_stopwatch_ignores_the_minutes_shortcuts(self):
        """A stopwatch has no length to change."""
        widget = self.make(mode="stopwatch")
        widget.adjust_minutes(1)
        widget.adjust_minutes(-1)
        self.assertEqual(widget.total, 120)
        self.assertEqual(widget.display_time(), "00:00")

    def test_adding_time_to_a_finished_countdown_allows_a_new_beep(self):
        """After DONE, more minutes make a countdown that can end (and beep) again."""
        widget = self.make()
        widget.resume()
        self.clock.now += 121
        widget.update()
        self.assertEqual(self.winsound.Beep.call_count, 3)  # one ring
        widget.adjust_minutes(1)
        self.assertEqual(widget.status()[0], "PAUSED")  # 1 minute left, not running
        widget.resume()
        self.clock.now += 61
        widget.update()
        self.assertEqual(self.winsound.Beep.call_count, 6)  # two rings

    def test_the_new_shortcuts_reach_every_timer(self):
        """pause_all, resume_all, more_minutes_all and fewer_minutes_all act on all timers."""
        first, second = self.make(), self.make(minutes="5")
        timer.resume_all()
        self.assertTrue(first.watch.running and second.watch.running)
        timer.pause_all()
        self.assertFalse(first.watch.running or second.watch.running)
        timer.more_minutes_all()
        self.assertEqual((first.total, second.total), (180, 360))
        timer.fewer_minutes_all()
        timer.fewer_minutes_all()
        self.assertEqual((first.total, second.total), (60, 240))  # first stops at one minute

    def test_a_timer_nobody_holds_disappears_from_the_registry(self):
        """The registry holds timers weakly, so that old ones do not pile up."""
        widget = self.make(label="Ghost")
        self.assertTrue(any(t.label == "Ghost" for t in timer._timers))
        del widget
        gc.collect()
        self.assertFalse(any(t.label == "Ghost" for t in timer._timers))

    # Not a proof of thread safety (tests cannot prove that), but a cheap guard: four
    # threads hammering toggle() and elapsed() would raise or corrupt the state if the
    # lock were removed.
    def test_the_stopwatch_can_be_used_from_two_threads(self):
        """The shortcut thread and the screen thread share it without errors."""
        watch = timer.Stopwatch()
        errors = []

        def hammer():
            """Toggle and read repeatedly, recording any exception."""
            try:
                for _ in range(200):
                    watch.toggle()
                    watch.elapsed()
            except Exception as error:  # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=hammer) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])


class BaseRefreshTest(unittest.TestCase):
    """Widget.refresh_seconds(): no special rate unless a widget asks."""

    def test_the_default_is_none(self):
        """Ordinary widgets follow the daemon's interval."""
        base.Widget.type = "ram"
        self.assertIsNone(base.Widget({}).refresh_seconds())


if __name__ == "__main__":
    unittest.main()
