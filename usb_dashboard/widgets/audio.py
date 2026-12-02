"""Audio card: default Windows playback and recording devices (through pycaw).

pycaw wraps the Windows Core Audio COM interfaces. The "default" devices are
the ones the user picked in the sound settings, so the card follows them when
they change (headphones plugged in, for instance).
"""

from __future__ import annotations

import threading

from usb_dashboard.api import metrics_client
from usb_dashboard.palette import CYAN, ERROR, MUTED, TEXT
from usb_dashboard.utils.drawing import bar, card, fit, get_font, maybe

from .base import Widget


# Windows' audio interfaces (COM) must be initialised in each thread that uses them. The
# web API does it by chance, but the daemon's thread did not: its reads failed with "CoInitialize
# has not been called", and the card showed "No device". Initialising once per thread is cheap,
# and a second call on the same thread is harmless.
_com = threading.local()


def ensure_com() -> None:
    """Initialise COM in the calling thread, once."""
    if getattr(_com, "ready", False):
        return
    import comtypes

    comtypes.CoInitialize()
    _com.ready = True


# The last reason written for each direction, so that a repeated failure is not logged again.
_reported: dict[str, str] = {}


def _report_missing(kind: str, error: Exception) -> None:
    """Write why a direction has no device, unless the same reason was already written."""
    reason = f"{type(error).__name__}: {error}"
    if _reported.get(kind) != reason:
        _reported[kind] = reason
        print(f"audio {kind.lower()} unavailable: {reason}", flush=True)


def audio_devices() -> list[tuple[str, str, float | None, bool]]:
    """Return (kind, name, volume %, muted) for the default output and input."""
    # Imported here, not at the top: pycaw loads COM libraries, which is slow and
    # only useful when an audio widget is actually shown.
    from pycaw.pycaw import AudioUtilities

    ensure_com()

    # One entry per direction. The getters ask Windows for the *default* device
    # of each, which is what applications use unless told otherwise.
    devices = []
    for kind, getter in (("OUTPUT", AudioUtilities.GetSpeakers),
                         ("INPUT", AudioUtilities.GetMicrophone)):
        try:
            device = getter()
            if device is None:
                raise OSError
            # Depending on the pycaw version, the getters return a wrapper or the
            # raw COM object; normalise to the wrapper, which has the name.
            if not hasattr(device, "FriendlyName"):  # raw IMMDevice
                device = AudioUtilities.CreateDevice(device)
            volume = device.EndpointVolume
            devices.append((kind, device.FriendlyName,
                            volume.GetMasterVolumeLevelScalar() * 100,
                            bool(volume.GetMute())))
        except Exception as error:  # no device, or COM error
            # Deliberately broad: COM raises many unrelated exception types, and a
            # missing microphone must not take the whole dashboard down. The reason is
            # written to the log, once for each distinct reason, so that a silent failure
            # in the daemon can be told apart from a machine without a device.
            _report_missing(kind, error)
            devices.append((kind, "No device", None, False))
    return devices


class Audio(Widget):
    """One line per device: its name and its volume, or "MUTED" when muted."""

    type = "audio"

    def __init__(self, options) -> None:
        super().__init__(options)
        self.devices: list = []

    def update(self) -> None:
        """Ask the metrics service for the default devices, their volume and mute state.

        The service reads Windows once for every screen and web page, as it does for the
        processor and the memory. Without its answer, both lines say "No device".
        """
        figures = (metrics_client.default().metrics() or {}).get("audio") or []
        self.devices = [(item["kind"], item["name"], item["volume"], item["muted"])
                        for item in figures]
        if not self.devices:
            self.devices = [("OUTPUT", "No device", None, False),
                            ("INPUT", "No device", None, False)]

    def draw(self, draw) -> None:
        """Draw one line per enabled device."""
        width, height = self.size
        # Each device takes a 22 px line: its kind (OUTPUT / INPUT) at the left,
        # then its name, then the volume at the right with a small bar before it.
        card(draw, (0, 0, width - 1, height - 1), "AUDIO")
        name_font, label_font = get_font(14, "SemiCondensed"), get_font(12, "SemiCondensed")
        # audio_devices() always returns the output first, then the input: pair
        # them with their options in that order, and keep the enabled ones.
        shown = [device for device, field in zip(self.devices, ("show_output", "show_input"))
                 if self.options[field]]
        right = width - 9
        for index, (kind, name, volume, muted) in enumerate(shown):
            y = 39 + index * 22  # the lines shown are packed from the top
            draw.text((8, y), kind, font=label_font, fill=MUTED, anchor="ls")
            # Leave room on the right for the volume and its bar.
            draw.text((65, y), fit(draw, name, name_font, 250), font=name_font,
                      fill=TEXT, anchor="ls")
            if muted:
                draw.text((right, y), "MUTED", font=get_font(15), fill=ERROR, anchor="rs")
            else:
                draw.text((right, y), maybe(volume, lambda v: f"{v:.0f}%"),
                          font=get_font(15), fill=TEXT, anchor="rs")
                bar(draw, 325, y - 8, 90, volume, CYAN)
