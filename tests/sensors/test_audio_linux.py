"""Tests of the Linux audio reader: pactl's JSON, with fake command outputs.

No PulseAudio or PipeWire is needed: the runner that calls pactl is replaced by a
function that answers with JSON in the form pactl prints.
"""

import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from usb_dashboard.sensors import audio_linux

INFO = {"default_sink_name": "alsa_output.pci-0000_00_1f.3.analog-stereo",
        "default_source_name": "alsa_input.pci-0000_00_1f.3.analog-stereo"}
SINKS = [
    {"name": "alsa_output.hdmi", "description": "HDMI output", "mute": False,
     "volume": {"front-left": {"value_percent": "100%"}}},
    {"name": "alsa_output.pci-0000_00_1f.3.analog-stereo",
     "description": "Built-in Audio Analog Stereo", "mute": False,
     "volume": {"front-left": {"value": 32768, "value_percent": "50%"},
                "front-right": {"value": 39321, "value_percent": "60%"}}},
]
SOURCES = [
    {"name": "alsa_input.pci-0000_00_1f.3.analog-stereo", "description": "Internal Microphone",
     "mute": True, "volume": {"mono": {"value_percent": "30%"}}},
]


def fake_pactl(info=INFO, sinks=SINKS, sources=SOURCES):
    """A runner that answers like pactl for the three commands the module uses."""
    answers = {("info",): info, ("list", "sinks"): sinks, ("list", "sources"): sources}

    def run(arguments):
        """The text pactl would print for these arguments."""
        return json.dumps(answers[tuple(arguments)])

    return run


class VolumeTest(unittest.TestCase):
    """The volume of a device: the average of its channels, in percent."""

    def test_the_channels_are_averaged(self):
        """Two channels at 50 % and 60 %: 55 %."""
        volume = {"front-left": {"value_percent": "50%"}, "front-right": {"value_percent": "60%"}}
        self.assertAlmostEqual(audio_linux.volume_percent(volume), 55.0)

    def test_a_device_without_volume_gives_none(self):
        """No channels, or a value that is not a number: None (the other channels still count)."""
        self.assertIsNone(audio_linux.volume_percent({}))
        self.assertIsNone(audio_linux.volume_percent("not a volume"))
        self.assertEqual(audio_linux.volume_percent({"a": {"value_percent": "??"},
                                                     "b": {"value_percent": "20%"}}), 20.0)


class FindDeviceTest(unittest.TestCase):
    """Finding the default device in a listing."""

    def test_the_device_with_the_default_name(self):
        """The description, the volume and the mute state of the named device."""
        found = audio_linux.find_device(SINKS, INFO["default_sink_name"])
        self.assertEqual(found, ("Built-in Audio Analog Stereo", 55.0, False))

    def test_a_missing_device_is_none(self):
        """A default name that is not in the listing, or no name at all: None."""
        self.assertIsNone(audio_linux.find_device(SINKS, "alsa_output.unplugged"))
        self.assertIsNone(audio_linux.find_device(SINKS, None))

    def test_the_name_is_used_when_there_is_no_description(self):
        """No description field: the device's own name is shown."""
        listing = [{"name": "bare", "volume": {}, "mute": False}]
        self.assertEqual(audio_linux.find_device(listing, "bare"), ("bare", None, False))


class AudioDevicesTest(unittest.TestCase):
    """audio_devices(): the same (kind, name, volume, muted) tuples as on Windows."""

    def test_output_then_input_from_the_defaults(self):
        """The default sink is the output, the default source the input (muted here)."""
        self.assertEqual(audio_linux.audio_devices(fake_pactl()), [
            ("OUTPUT", "Built-in Audio Analog Stereo", 55.0, False),
            ("INPUT", "Internal Microphone", 30.0, True),
        ])

    def test_a_missing_default_is_no_device(self):
        """The defaults name devices the listing does not have: "No device"."""
        info = {"default_sink_name": "gone", "default_source_name": "gone too"}
        self.assertEqual(audio_linux.audio_devices(fake_pactl(info=info)), [
            ("OUTPUT", "No device", None, False),
            ("INPUT", "No device", None, False),
        ])

    def test_no_pulseaudio_means_no_device_for_both(self):
        """pactl cannot reach the server (it fails): both directions say "No device"."""
        def failing(arguments):
            """A runner whose command fails, as pactl does without a server."""
            raise subprocess.CalledProcessError(1, "pactl")
        self.assertEqual(audio_linux.audio_devices(failing), [
            ("OUTPUT", "No device", None, False),
            ("INPUT", "No device", None, False),
        ])

    def test_one_failing_listing_does_not_hide_the_other(self):
        """The sources cannot be listed, the sinks can: the output still shows."""
        base = fake_pactl()

        def partly_failing(arguments):
            """Lists the sinks, fails for the sources."""
            if arguments == ["list", "sources"]:
                raise OSError("pactl went away")
            return base(arguments)
        self.assertEqual(audio_linux.audio_devices(partly_failing), [
            ("OUTPUT", "Built-in Audio Analog Stereo", 55.0, False),
            ("INPUT", "No device", None, False),
        ])

    def test_unreadable_output_is_no_device(self):
        """Text that is not JSON: "No device", no exception."""
        self.assertEqual(audio_linux.audio_devices(lambda arguments: "not json")[0],
                         ("OUTPUT", "No device", None, False))


class RunPactlTest(unittest.TestCase):
    """The real runner: the command and its JSON format option (subprocess faked)."""

    def test_the_command_asks_for_json(self):
        """pactl is called with -f json, and its output is returned."""
        completed = SimpleNamespace(stdout='{"ok": true}')
        with mock.patch.object(audio_linux.subprocess, "run", return_value=completed) as run:
            self.assertEqual(audio_linux.run_pactl(["info"]), '{"ok": true}')
        self.assertEqual(run.call_args[0][0], ["pactl", "-f", "json", "info"])
        self.assertTrue(run.call_args[1]["check"])


if __name__ == "__main__":
    unittest.main()
