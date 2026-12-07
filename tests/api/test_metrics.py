"""Tests of the collector: the figures, their rates, the snapshot and the process lists.

Every reading is a fake (a function returning a value the test chooses), and the
clock is moved by hand, so the rates can be checked exactly and nothing waits.
"""

import io
import threading
import types
import unittest
from unittest import mock

from dashboard.api import history, metrics
from dashboard.api.metrics import Collector, Readers


def readers(**changes):
    """Readers that all give nothing, except the ones named in the arguments."""
    values = {
        "perf": lambda: (None, None),
        "afterburner": lambda: {},
        "rtss_fps": lambda: None,
        "nvidia": lambda: None,
        "memory": lambda: None,
        "network": lambda: None,
        "disk": lambda: None,
        "processes": lambda: [],
        "drive_usage": lambda drive: 0.0,
        "static": lambda: {},
        **changes,
    }
    return Readers(**values)


class FakeClock:
    """A clock the test moves by hand (the rates are measured with it)."""

    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def collector(clock, **changes):
    """A collector that is not started: the test calls sample_once() itself."""
    return Collector(readers(**changes), history.History(clock), clock=clock)


class FigureTest(unittest.TestCase):
    """cpu_figures() and gpu_figures(): the raw readings turned into the card's figures."""

    def test_usage_is_capped_at_100(self):
        """A boosting CPU can report more than 100 %: 100 is the most shown."""
        self.assertEqual(metrics.cpu_figures(130.0, 80.0, 4000, {})["usage"], 100.0)

    def test_frequency_is_the_base_one_scaled_by_the_performance(self):
        """80 % of a 4000 MHz base is 3200 MHz."""
        self.assertEqual(metrics.cpu_figures(50.0, 80.0, 4000, {})["mhz"], 3200.0)

    def test_no_base_frequency_means_no_frequency(self):
        """Without a base frequency the performance percentage means nothing."""
        self.assertIsNone(metrics.cpu_figures(10.0, 90.0, None, {})["mhz"])

    def test_the_temperature_is_found_whatever_its_name(self):
        """"CPU1 temperature" is a CPU temperature too."""
        figures = metrics.cpu_figures(1.0, 1.0, 1000, {"CPU1 temperature": 58.0})
        self.assertEqual(figures["temperature"], 58.0)

    def test_missing_counters_give_none(self):
        """A counter with no value leaves its figure unknown."""
        self.assertEqual(metrics.cpu_figures(None, None, 4000, {}),
                         {"usage": None, "mhz": None, "temperature": None})

    def test_gpu_figures_from_the_nvidia_driver(self):
        """With a card, its driver gives the usage, clock, temperature and fan."""
        figures = metrics.gpu_figures((30.0, 1500.0, 55.0, 1450.0), {}, 144.0)
        self.assertEqual(figures, {"usage": 30.0, "mhz": 1500.0, "temperature": 55.0,
                                   "fan": 1450.0, "fps": 144.0})

    def test_without_nvidia_afterburner_is_used(self):
        """Other cards fall back on MSI Afterburner's readings."""
        figures = metrics.gpu_figures(None, {"GPU usage": 20.0, "Core clock": 1000.0,
                                             "GPU temperature": 44.0, "Framerate": 60.0}, None)
        self.assertEqual((figures["usage"], figures["mhz"], figures["temperature"], figures["fps"]),
                         (20.0, 1000.0, 44.0, 60.0))

    def test_afterburners_tachometer_is_the_fan_not_its_percentage(self):
        """The RPM reading is used, the percentage ignored."""
        figures = metrics.gpu_figures(None, {"Fan tachometer": 900.0, "Fan speed": 40.0}, None)
        self.assertEqual(figures["fan"], 900.0)

    def test_rtss_has_priority_for_the_frame_rate(self):
        """RTSS knows which game is in the foreground."""
        self.assertEqual(metrics.gpu_figures(None, {"Framerate": 60.0}, 90.0)["fps"], 90.0)

    def test_a_stopped_fan_is_zero_not_missing(self):
        """Zero-fan mode is a real answer."""
        self.assertEqual(metrics.gpu_figures((1.0, 1.0, 1.0, 0.0), {}, None)["fan"], 0.0)


class TopProcessesTest(unittest.TestCase):
    """metrics.top_processes(): grouping and ranking."""

    SNAPSHOTS = [("chrome", 10.0, 500), ("chrome", 15.0, 700), ("game", 20.0, 300),
                 ("System Idle Process", 90.0, 0), ("notepad", 0.0, 50)]

    def test_processes_with_the_same_name_are_added_up(self):
        """A browser with many processes is one line."""
        top = metrics.top_processes(self.SNAPSHOTS, "cpu", 3)
        self.assertEqual(top[0], ("chrome", 25.0))

    def test_the_idle_process_is_ignored(self):
        """"System Idle Process" is not a program."""
        names = [name for name, _ in metrics.top_processes(self.SNAPSHOTS, "cpu", 10)]
        self.assertNotIn("System Idle Process", names)

    def test_sorting_by_memory(self):
        """The ranking can use memory instead of CPU."""
        top = metrics.top_processes(self.SNAPSHOTS, "memory", 2)
        self.assertEqual(top, [("chrome", 1200.0), ("game", 300.0)])

    def test_only_count_rows_are_kept(self):
        """The list is cut to the number of rows asked."""
        self.assertEqual(len(metrics.top_processes(self.SNAPSHOTS, "cpu", 2)), 2)

    def test_ties_keep_a_stable_order(self):
        """Equal values are ordered by name, so that rows do not swap between refreshes."""
        tied = [("b", 5.0, 0), ("a", 5.0, 0)]
        self.assertEqual([n for n, _ in metrics.top_processes(tied, "cpu", 2)], ["a", "b"])


# psutil's process list is different on every machine and at every instant, so the
# reading is tested with hand-made processes shaped like the ones psutil returns: an
# object whose `info` dictionary holds the requested fields (None when unreadable).


class ReadProcessesTest(unittest.TestCase):
    """metrics.read_processes(): psutil's list, normalised."""

    def fake_process(self, name, cpu, rss):
        """A process as psutil.process_iter gives it, with its info dictionary."""
        info = {"name": name, "cpu_percent": cpu,
                "memory_info": types.SimpleNamespace(rss=rss) if rss is not None else None}
        return types.SimpleNamespace(info=info)

    def test_cpu_is_a_share_of_the_whole_machine(self):
        """A process using 800 % of 16 cores uses half of the machine."""
        found = [self.fake_process("a.exe", 800.0, 1000)]
        with mock.patch.object(metrics.psutil, "cpu_count", return_value=16), \
                mock.patch.object(metrics.psutil, "process_iter", return_value=found):
            self.assertEqual(metrics.read_processes(), [("a", 50.0, 1000)])

    def test_unreadable_fields_count_as_zero(self):
        """Protected processes give None for some fields: they become zero."""
        found = [self.fake_process(None, None, None)]
        with mock.patch.object(metrics.psutil, "cpu_count", return_value=None), \
                mock.patch.object(metrics.psutil, "process_iter", return_value=found):
            self.assertEqual(metrics.read_processes(), [("?", 0.0, 0)])


class PickAddressTest(unittest.TestCase):
    """metrics.pick_address(): the address of this computer on the local network."""

    def test_the_home_network_comes_first(self):
        """192.168 is preferred to the virtual adapters' addresses."""
        self.assertEqual(metrics.pick_address(["172.20.0.5", "10.0.0.2", "192.168.1.15"]), "192.168.1.15")

    def test_then_the_ten_network_then_the_172_range(self):
        """Without a home network, the other private ranges are used in that order."""
        self.assertEqual(metrics.pick_address(["172.20.0.5", "10.0.0.2"]), "10.0.0.2")
        self.assertEqual(metrics.pick_address(["172.20.0.5"]), "172.20.0.5")

    def test_loopback_and_link_local_are_never_shown(self):
        """127.x and 169.254.x are not addresses of the network."""
        self.assertIsNone(metrics.pick_address(["127.0.0.1", "169.254.3.3"]))
        self.assertIsNone(metrics.pick_address([]))

    def test_a_public_address_is_still_shown_when_nothing_else_is(self):
        """A computer on a public address still has one to show."""
        self.assertEqual(metrics.pick_address(["8.8.4.4"]), "8.8.4.4")


class SampleTest(unittest.TestCase):
    """Collector.sample_once(): one round of readings, turned into the snapshot."""

    def setUp(self):
        """A collector on a clock the test moves by hand."""
        self.clock = FakeClock()

    @staticmethod
    def rates(snapshot):
        """The download and upload of a snapshot (the address is tested elsewhere)."""
        return {"down": snapshot["network"]["down"], "up": snapshot["network"]["up"]}

    def test_the_first_sample_has_no_rates(self):
        """A rate needs two readings: the first network sample gives none."""
        sampler = collector(self.clock, network=lambda: (1000, 500))
        self.assertEqual(self.rates(sampler.sample_once()), {"down": None, "up": None})

    def test_rates_are_the_difference_over_the_time(self):
        """4000 bytes received and 2000 sent in 2 seconds: 2000 and 1000 bytes per second."""
        totals = iter([(0, 0), (4000, 2000)])
        sampler = collector(self.clock, network=lambda: next(totals))
        sampler.sample_once()
        self.clock.now += 2
        self.assertEqual(self.rates(sampler.sample_once()), {"down": 2000.0, "up": 1000.0})

    def test_disk_rates_come_from_the_disk_counters(self):
        """The read and write rates of all disks together."""
        totals = iter([(0, 0), (6000, 3000)])
        sampler = collector(self.clock, disk=lambda: next(totals))
        sampler.sample_once()
        self.clock.now += 3
        self.assertEqual(sampler.sample_once()["disk_io"], {"read": 2000.0, "write": 1000.0})

    def test_no_disk_statistics_means_no_disk_rates(self):
        """A machine without disk counters gives no rates, not zeros."""
        self.assertEqual(collector(self.clock).sample_once()["disk_io"],
                         {"read": None, "write": None})

    def test_a_missing_network_reading_gives_no_rate(self):
        """A reading that is absent gives no figure this time."""
        sampler = collector(self.clock, network=lambda: None)
        self.assertEqual(self.rates(sampler.sample_once()), {"down": None, "up": None})

    def test_the_cpu_uses_the_base_frequency_from_the_static_facts(self):
        """Once the static facts are loaded, the CPU frequency is known."""
        sampler = collector(self.clock, perf=lambda: (50.0, 80.0),
                            static=lambda: {"cpu_base_mhz": 4000})
        sampler._load_static()
        self.assertEqual(sampler.sample_once()["cpu"]["mhz"], 3200.0)

    def test_the_memory_and_the_processes_are_in_the_snapshot(self):
        """The RAM figures, and the two rankings of the largest programs."""
        processes = [("chrome", 5.0, 3000), ("game", 9.0, 1000)]
        sampler = collector(self.clock, memory=lambda: (8, 32, 25.0),
                            processes=lambda: processes)
        sampler.sample_processes()
        snapshot = sampler.sample_once()
        self.assertEqual(snapshot["ram"], {"used": 8, "total": 32, "percent": 25.0})
        self.assertEqual(snapshot["processes"]["cpu"], [("game", 9.0), ("chrome", 5.0)])
        self.assertEqual(snapshot["processes"]["memory"], [("chrome", 3000), ("game", 1000)])

    def test_the_address_is_in_the_network_part_of_the_snapshot(self):
        """The widget of the network reads it from the snapshot."""
        snapshot = collector(self.clock, address=lambda: "192.168.1.15").sample_once()
        self.assertEqual(snapshot["network"]["address"], "192.168.1.15")

    def test_the_graphs_record_the_same_figures(self):
        """The history gets the usage of the CPU and the GPU, the RAM percentage and the rates."""
        store = history.History(self.clock)
        sampler = Collector(readers(perf=lambda: (42.0, None),
                                    nvidia=lambda: (30.0, None, None, None),
                                    memory=lambda: (8, 32, 25.0)), store, clock=self.clock)
        sampler.sample_once()
        self.assertEqual((store.series("cpu", 60), store.series("gpu", 60),
                          store.series("ram", 60)), ([42.0], [30.0], [25.0]))

    def test_a_failing_reader_only_blanks_its_own_figures(self):
        """A broken sensor must not blank the other figures."""
        def broken():
            raise RuntimeError("sensor")
        snapshot = collector(self.clock, perf=broken, memory=lambda: (1, 2, 50.0)).sample_once()
        self.assertIsNone(snapshot["cpu"]["usage"])
        self.assertEqual(snapshot["ram"]["percent"], 50.0)

    def test_latest_is_none_until_the_first_sample(self):
        """The API has nothing to say before the first round."""
        sampler = collector(self.clock)
        self.assertIsNone(sampler.latest())
        snapshot = sampler.sample_once()
        self.assertIs(sampler.latest(), snapshot)


class AudioFiguresTest(unittest.TestCase):
    """metrics.audio_figures(): the two audio entries, output first, whatever the readings."""

    def test_the_output_and_the_input_are_in_that_order(self):
        """Readings given in any order come out as output then input."""
        devices = [("INPUT", "Mic", 40.0, True), ("OUTPUT", "Speakers", 75.0, False)]
        self.assertEqual(metrics.audio_figures(devices), [
            {"kind": "OUTPUT", "name": "Speakers", "volume": 75.0, "muted": False},
            {"kind": "INPUT", "name": "Mic", "volume": 40.0, "muted": True}])

    def test_no_reading_gives_two_no_device_entries(self):
        """None (the reader failed or has nothing) is the fallback, never a missing list."""
        for devices in (None, []):
            with self.subTest(devices=devices):
                self.assertEqual(metrics.audio_figures(devices), [
                    {"kind": "OUTPUT", "name": "No device", "volume": None, "muted": False},
                    {"kind": "INPUT", "name": "No device", "volume": None, "muted": False}])

    def test_a_missing_direction_is_filled_with_no_device(self):
        """Only the output is known: the input is shown as no device."""
        figures = metrics.audio_figures([("OUTPUT", "Speakers", 10.0, False)])
        self.assertEqual(figures[1], {"kind": "INPUT", "name": "No device",
                                      "volume": None, "muted": False})


class CpuThreadsAndAudioSnapshotTest(unittest.TestCase):
    """The snapshot gets the thread count (static fact) and the audio entries."""

    def setUp(self):
        """A collector on a clock the test moves by hand."""
        self.clock = FakeClock()

    def test_the_thread_count_is_unknown_until_the_static_facts_are_loaded(self):
        """Before the background read, the thread count is None, like the other facts."""
        self.assertIsNone(collector(self.clock).sample_once()["cpu"]["threads"])

    def test_the_thread_count_comes_from_the_static_facts(self):
        """Once loaded, the cpu part carries the logical processor count."""
        sampler = collector(self.clock, static=lambda: {"cpu_threads": 16})
        sampler._load_static()
        self.assertEqual(sampler.sample_once()["cpu"]["threads"], 16)

    def test_the_cpu_keeps_its_three_figures_and_the_thread_count(self):
        """The usage, frequency and temperature are still there next to the threads."""
        sampler = collector(self.clock, perf=lambda: (50.0, 50.0),
                            afterburner=lambda: {"CPU temperature": 61.0},
                            static=lambda: {"cpu_base_mhz": 4000, "cpu_threads": 8})
        sampler._load_static()
        cpu = sampler.sample_once()["cpu"]
        self.assertEqual(cpu, {"usage": 50.0, "mhz": 2000.0, "temperature": 61.0, "threads": 8})

    def test_the_snapshot_has_the_two_audio_entries(self):
        """The reader's devices are in the snapshot, output first."""
        devices = [("OUTPUT", "Speakers", 30.0, False), ("INPUT", "Mic", 80.0, False)]
        snapshot = collector(self.clock, audio=lambda: devices).sample_once()
        self.assertEqual([entry["kind"] for entry in snapshot["audio"]], ["OUTPUT", "INPUT"])
        self.assertEqual(snapshot["audio"][0], {"kind": "OUTPUT", "name": "Speakers",
                                                "volume": 30.0, "muted": False})

    def test_a_default_reader_gives_no_device_for_both(self):
        """Without an audio reader (the default), the snapshot still has the two entries."""
        snapshot = collector(self.clock).sample_once()
        self.assertEqual([entry["name"] for entry in snapshot["audio"]], ["No device", "No device"])

    def test_a_failing_audio_reader_gives_no_device_and_does_not_blank_the_rest(self):
        """A COM error in the audio reader is contained: the other figures are still there."""
        def broken():
            raise OSError("COM error")
        snapshot = collector(self.clock, audio=broken, memory=lambda: (1, 2, 50.0)).sample_once()
        self.assertEqual(snapshot["audio"], [
            {"kind": "OUTPUT", "name": "No device", "volume": None, "muted": False},
            {"kind": "INPUT", "name": "No device", "volume": None, "muted": False}])
        self.assertEqual(snapshot["ram"]["percent"], 50.0)

    def test_the_process_rankings_keep_up_to_ten_rows(self):
        """The web dashboard can ask for ten rows, so the collector keeps ten."""
        processes = [(f"p{index}", float(index), index) for index in range(12)]
        sampler = collector(self.clock, processes=lambda: processes)
        sampler.sample_processes()
        self.assertEqual(len(sampler.sample_once()["processes"]["cpu"]), 10)


class ProcessThreadTest(unittest.TestCase):
    """The programs are listed apart from the round, which only takes their last rankings."""

    def test_the_round_does_not_read_the_programs(self):
        """A slow list of programs must never hold up the other figures (and the API)."""
        reads = []
        sampler = collector(FakeClock(), processes=lambda: reads.append(1) or [])
        sampler.sample_once()
        sampler.sample_once()
        self.assertEqual(reads, [])

    def test_the_rankings_are_empty_before_the_first_list(self):
        """The snapshot always has its two rankings, empty until the programs are read."""
        self.assertEqual(collector(FakeClock()).sample_once()["processes"],
                         {"cpu": [], "memory": []})

    def test_each_round_takes_the_last_rankings(self):
        """A new list of programs shows in the next round."""
        lists = iter([[("a", 1.0, 10)], [("b", 2.0, 20)]])
        sampler = collector(FakeClock(), processes=lambda: next(lists))
        sampler.sample_processes()
        self.assertEqual(sampler.sample_once()["processes"]["cpu"], [("a", 1.0)])
        sampler.sample_processes()
        self.assertEqual(sampler.sample_once()["processes"]["cpu"], [("b", 2.0)])

    def test_a_failing_list_gives_empty_rankings(self):
        """A broken reader of programs is contained like any other source."""
        def broken():
            raise OSError("refused")
        with mock.patch("builtins.print"):
            rankings = collector(FakeClock(), processes=broken).sample_processes()
        self.assertEqual(rankings, {"cpu": [], "memory": []})

    def test_programs_missing_are_reported_and_then_back(self):
        """The diagnosis follows the last list: empty for a few rounds, then filled."""
        lines = []
        programs = []
        sampler = Collector(readers(processes=lambda: programs), history.History(FakeClock()),
                            clock=FakeClock(), report=lines.append)
        sampler.sample_processes()
        for _ in range(metrics.PROBLEM_ROUNDS):
            sampler.sample_once()
        self.assertTrue(any(line.startswith("no data:") and "process" in line.lower()
                            for line in lines))
        programs.append(("a", 1.0, 10))
        sampler.sample_processes()
        sampler.sample_once()
        self.assertIn("data is back: processes", lines)

    def test_run_lists_the_programs_on_their_own_thread(self):
        """run() starts the process thread, which reads the programs at once."""
        listed = threading.Event()
        sampler = Collector(readers(processes=lambda: listed.set() or []),
                            history.History(FakeClock()), interval=60, process_interval=60)
        with mock.patch.object(metrics, "FIRST_GAP_SECONDS", 0):
            sampler.start()
            self.assertTrue(listed.wait(5))
            sampler.stop()
            sampler.join(5)
        self.assertFalse(sampler.is_alive())

    def test_a_bug_in_the_process_loop_is_reported_and_the_loop_goes_on(self):
        """An unexpected error in a listing does not end the process thread."""
        sampler = collector(FakeClock())
        sampler.process_interval = 0
        calls = []

        def flaky():
            """Fail once, then stop the loop."""
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("listing bug")
            sampler.stop()
        with mock.patch.object(sampler, "sample_processes", side_effect=flaky), \
                mock.patch("builtins.print") as printed:
            sampler._process_loop()  # in this thread: the test waits for nothing
        self.assertEqual(len(calls), 2)
        self.assertIn("listing bug", printed.call_args[0][0])


class StaticTest(unittest.TestCase):
    """The facts that do not change are read once, and can be empty."""

    def test_empty_until_loaded(self):
        """Nothing is known before the background read."""
        self.assertEqual(collector(FakeClock()).static(), {})

    def test_loaded_facts_are_kept(self):
        """After the read, the facts are there."""
        sampler = collector(FakeClock(), static=lambda: {"cpu_name": "Ryzen"})
        sampler._load_static()
        self.assertEqual(sampler.static(), {"cpu_name": "Ryzen"})

    def test_a_failing_static_read_gives_no_facts(self):
        """A slow or broken read leaves the facts empty, without stopping anything."""
        def broken():
            raise OSError("no PowerShell")
        sampler = collector(FakeClock(), static=broken)
        sampler._load_static()
        self.assertEqual(sampler.static(), {})


class ThreadTest(unittest.TestCase):
    """The collector's own thread: it samples until it is stopped."""

    def test_it_samples_until_stopped(self):
        """run() samples at once and then waits; stop() ends it promptly."""
        sampled = threading.Event()
        sampler = Collector(readers(perf=lambda: sampled.set() or (None, None)),
                            history.History(FakeClock()), interval=60)
        with mock.patch.object(metrics, "FIRST_GAP_SECONDS", 0):
            sampler.start()
            self.assertTrue(sampled.wait(5))  # the first sample is taken at once
            sampler.stop()
            sampler.join(5)
        self.assertFalse(sampler.is_alive())

    def test_a_bug_in_a_round_is_reported_once_and_sampling_goes_on(self):
        """An unexpected error must not stop the figures for ever, nor flood the log."""
        sampler = Collector(readers(), history.History(FakeClock()), interval=0)
        rounds = []

        def flaky():
            """Fail on the first round, then stop the loop on the second."""
            rounds.append(1)
            if len(rounds) == 1:
                raise RuntimeError("bug")
            sampler.stop()
        with mock.patch.object(sampler, "sample_once", side_effect=flaky), \
                mock.patch.object(metrics, "FIRST_GAP_SECONDS", 0), \
                mock.patch("builtins.print") as printed:
            sampler.run()  # run in this thread: the test waits for nothing
        self.assertEqual(len(rounds), 2)
        printed.assert_called_once()
        self.assertIn("bug", printed.call_args[0][0])

    def test_it_is_a_daemon_thread(self):
        """It must never keep the program alive."""
        self.assertTrue(collector(FakeClock()).daemon)


if __name__ == "__main__":
    unittest.main()


class AudioDiagnosisTest(unittest.TestCase):
    """The audio figures are checked as figures: a working device is not reported missing."""

    def test_working_audio_is_not_reported_missing(self):
        lines = []
        collector = Collector(readers(audio=lambda: [("OUTPUT", "Speakers", 30.0, False),
                                                     ("INPUT", "Mic", 80.0, False)]),
                              history.History(FakeClock()), clock=FakeClock(), report=lines.append)
        for _ in range(metrics.PROBLEM_ROUNDS + 1):
            collector.sample_once()
        self.assertFalse(any("audio" in line for line in lines))


class SafelyTest(unittest.TestCase):
    """A failing reader gives its default, and its failure is written once."""

    def test_a_failure_gives_the_default_and_is_written_once(self):
        def broken():
            raise OSError("no device")
        metrics._failures.clear()
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertIsNone(metrics._safely(broken, None))
            self.assertIsNone(metrics._safely(broken, None))
        self.assertEqual(out.getvalue().count("failed: OSError: no device"), 1)


class DiagnosisReportTest(unittest.TestCase):
    """The collector writes one line when a source starts to miss, and one when it is back."""

    def collector(self, lines, **changes):
        return Collector(readers(**changes), history.History(FakeClock()), clock=FakeClock(),
                         report=lines.append)

    def test_a_missing_monitoring_program_is_reported_once(self):
        """Afterburner gives nothing: one line at the first round, none at the next."""
        lines = []
        collector = self.collector(lines)
        for _ in range(metrics.PROBLEM_ROUNDS + 2):
            collector.sample_once()
        self.assertEqual(sum(line.startswith("no data: MSI Afterburner") for line in lines), 1)

    def test_a_source_missing_for_a_round_or_two_is_not_reported(self):
        """A reader that is slow at start-up does not raise a false alarm."""
        lines = []
        collector = self.collector(lines)
        collector.sample_once()
        collector.sample_once()
        self.assertFalse(any(line.startswith("no data") for line in lines))

    def test_a_source_that_comes_back_is_reported(self):
        lines = []
        collector = self.collector(lines, afterburner=lambda: {})
        for _ in range(metrics.PROBLEM_ROUNDS):
            collector.sample_once()
        collector.readers = readers(afterburner=lambda: {"CPU temperature": 60.0})
        collector.sample_once()
        self.assertTrue(any(line.startswith("data is back: afterburner") for line in lines))
