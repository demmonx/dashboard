"""What the collector reports when a source of figures gives nothing.

A missing figure on the screen or on the web page is hard to explain: the dashboard only
shows a dash. The collector therefore checks, on every round, which sources gave a reading,
and the daemon's log says which ones are missing and what to start to get them back. This
module holds the texts and the rule, with no reading of the hardware, so it can be tested
on any machine.
"""

from __future__ import annotations

# The message for each source, by name. It says what is missing and what to do about it.
MESSAGES: dict[str, str] = {
    "afterburner": "MSI Afterburner gives no readings: the CPU and GPU temperatures and the GPU fan "
                   "speed are missing. Start Afterburner with its hardware monitoring enabled.",
    "rtss": "RivaTuner Statistics Server (RTSS) gives no frame rate: the FPS is missing. Start RTSS, "
            "which is installed with Afterburner.",
    "nvidia": "The NVIDIA library (NVML) gives no GPU reading: the GPU usage, clock and temperature "
              "come from Afterburner only, and are missing if it does not run.",
    "perf": "The Windows performance counters give no processor usage or frequency.",
    "memory": "The memory figures are unavailable.",
    "network": "The network figures are unavailable.",
    "disk": "The disk figures are unavailable.",
    "processes": "The list of processes is unavailable.",
    "audio": "No audio device was found: the default output and input are missing.",
}


def problems(has_reading: dict[str, bool]) -> dict[str, str]:
    """The messages of the sources that gave no reading this round, by source name.

    `has_reading` tells, for each source, whether it gave something usable; a source not
    mentioned is taken as working, so that a new source does not start with a warning.
    """
    return {name: MESSAGES[name] for name, works in has_reading.items()
            if not works and name in MESSAGES}
