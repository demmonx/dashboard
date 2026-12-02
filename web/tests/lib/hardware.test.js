import { describe, expect, it } from "vitest";
import {
  audioRows,
  driveLines,
  formatFan,
  formatSpeed,
  formatFps,
  formatMegabytes,
  formatThreads,
  formatVolume,
  graphicsLines,
  hasLines,
  isOn,
  memoryLines,
  networkAddress,
  networkRates,
  processorLines,
  processRows,
  usageViewOf,
} from "../../src/lib/hardware.js";

describe("usage views", () => {
  it("draws a processor, graphics card or memory graph from its own history", () => {
    expect(usageViewOf("processor", { usage_style: "graph" })).toEqual({ style: "graph", metric: "cpu" });
    expect(usageViewOf("graphics", { usage_style: "graph" })).toEqual({ style: "graph", metric: "gpu" });
    expect(usageViewOf("memory", { usage_style: "graph" })).toEqual({ style: "graph", metric: "ram" });
  });

  it("falls back to the bar for a drive graph, since the drive has no usage history", () => {
    expect(usageViewOf("drive", { usage_style: "graph" })).toEqual({ style: "bar", metric: null });
  });

  it("keeps the other styles on the drive, which read the drive's usage from the API", () => {
    expect(usageViewOf("drive", { usage_style: "gauge" })).toEqual({ style: "gauge", metric: null });
    expect(usageViewOf("drive", { usage_style: "percent" })).toEqual({ style: "percent", metric: null });
  });

  it("gives the bar when no style is stored, as before the option existed", () => {
    expect(usageViewOf("processor", {})).toEqual({ style: "bar", metric: "cpu" });
    expect(usageViewOf("memory", undefined)).toEqual({ style: "bar", metric: "ram" });
    expect(usageViewOf("drive", { usage_style: "pie" })).toEqual({ style: "bar", metric: null });
  });
});

const cpu = { usage: 42, mhz: 3600, temperature: 61.4, threads: 16 };
const gpu = { usage: 70, mhz: 1800, temperature: 55, fan: 1200, fps: 144 };
const ram = { used: 8 * 1024 ** 3, total: 16 * 1024 ** 3, percent: 50 };
const audio = [
  { kind: "OUTPUT", name: "Speakers", volume: 35, muted: false },
  { kind: "INPUT", name: "Microphone", volume: 80, muted: true },
];

describe("isOn", () => {
  it("is on unless the option is explicitly false", () => {
    expect(isOn({}, "show_threads")).toBe(true);
    expect(isOn({ show_threads: true }, "show_threads")).toBe(true);
    expect(isOn({ show_threads: false }, "show_threads")).toBe(false);
    expect(isOn(undefined, "show_threads")).toBe(true);
  });
});

describe("processor lines", () => {
  it("draws the usage first, then the three lines in order when all are on", () => {
    const options = { show_usage: true, show_frequency: true, show_temperature: true, show_threads: true };
    expect(processorLines(options, cpu)).toEqual([
      { label: "Usage", text: "42%", usage: true, percent: 42 },
      { label: "Frequency", text: "3.60 GHz" },
      { label: "Temperature", text: "61 °C" },
      { label: "Threads", text: "16" },
    ]);
  });

  it("leaves out the usage when its option is off", () => {
    const lines = processorLines({ show_usage: false, show_frequency: true, show_temperature: false, show_threads: false }, cpu);
    expect(lines.map((line) => line.label)).toEqual(["Frequency"]);
  });

  it("leaves out a line whose option is off, so the others move up", () => {
    const lines = processorLines({ show_frequency: false, show_temperature: true, show_threads: true }, cpu);
    expect(lines.map((line) => line.label)).toEqual(["Usage", "Temperature", "Threads"]);
  });

  it("shows a dash for a missing value, never a zero", () => {
    const lines = processorLines({}, { mhz: null, temperature: null, threads: null });
    expect(lines.map((line) => line.text)).toEqual(["—", "—", "—", "—"]);
  });

  it("gives no line when every option is off", () => {
    const options = { show_usage: false, show_frequency: false, show_temperature: false, show_threads: false };
    expect(processorLines(options, cpu)).toEqual([]);
  });
});

describe("graphics lines", () => {
  it("draws the usage, then the frequency, temperature, fan in RPM and the frames per second", () => {
    expect(graphicsLines({}, gpu)).toEqual([
      { label: "Usage", text: "70%", usage: true, percent: 70 },
      { label: "Frequency", text: "1.80 GHz" },
      { label: "Temperature", text: "55 °C" },
      { label: "Fan", text: "1200 RPM" },
      { label: "Frames per second", text: "144 FPS" },
    ]);
  });

  it("drops the fan, the frames and the usage when their options are off", () => {
    const lines = graphicsLines({ show_usage: false, show_fan: false, show_fps: false }, gpu);
    expect(lines.map((line) => line.label)).toEqual(["Frequency", "Temperature"]);
  });

  it("shows dashes when the card has no reading", () => {
    expect(graphicsLines({}, { fan: null, fps: null }).map((line) => line.text)).toEqual([
      "—",
      "—",
      "—",
      "—",
      "—",
    ]);
  });
});

describe("memory lines", () => {
  it("draws the usage as a percentage and the used and total amounts in gibibytes", () => {
    expect(memoryLines({ show_usage: true, show_used: true, show_speed: false }, ram)).toEqual([
      { label: "Usage", text: "50%", usage: true, percent: 50 },
      { label: "Used / total", text: "8.0 GB / 16.0 GB" },
    ]);
  });

  it("leaves out the lines whose options are off", () => {
    expect(memoryLines({ show_usage: false, show_used: true, show_speed: false }, ram).map((line) => line.label))
      .toEqual(["Used / total"]);
    expect(memoryLines({ show_usage: true, show_used: false, show_speed: false }, ram).map((line) => line.label))
      .toEqual(["Usage"]);
  });

  it("shows the RAM speed after the amounts, as MT/s, when it is on", () => {
    expect(memoryLines({ show_usage: false, show_used: true, show_speed: true }, ram, 6000)).toEqual([
      { label: "Used / total", text: "8.0 GB / 16.0 GB" },
      { label: "Speed", text: "6000 MT/s" },
    ]);
  });

  it("leaves the speed out when its option is off, even if it is known", () => {
    expect(memoryLines({ show_usage: false, show_used: false, show_speed: false }, ram, 6000)).toEqual([]);
  });

  it("shows a dash for the speed while it is unknown", () => {
    expect(memoryLines({ show_usage: false, show_used: false, show_speed: true }, ram).map((line) => line.text))
      .toEqual(["—"]);
  });

  it("shows dashes when the memory has no reading", () => {
    expect(memoryLines({ show_speed: false }, null).map((line) => line.text)).toEqual(["—", "— / —"]);
    expect(memoryLines({}, null).map((line) => line.text)).toEqual(["—", "— / —", "—"]);
  });

  it("formats the speed in MT/s, with a dash when unknown", () => {
    expect(formatSpeed(6000)).toBe("6000 MT/s");
    expect(formatSpeed(null)).toBe("—");
  });
});

describe("drive lines", () => {
  it("draws the percentage used, then the read and write rates", () => {
    expect(driveLines({ show_usage: true, show_io: true }, 42, { read: 1500000, write: 0 })).toEqual([
      { label: "Usage", text: "42%", usage: true, percent: 42 },
      { label: "Read", text: "1.5 MB/s" },
      { label: "Write", text: "0 B/s" },
    ]);
  });

  it("leaves out the usage or the rates when their options are off", () => {
    expect(driveLines({ show_usage: false, show_io: true }, 42, { read: 2000, write: 3000 })).toEqual([
      { label: "Read", text: "2.0 KB/s" },
      { label: "Write", text: "3.0 KB/s" },
    ]);
    expect(driveLines({ show_usage: true, show_io: false }, 42, {})).toEqual([
      { label: "Usage", text: "42%", usage: true, percent: 42 },
    ]);
  });

  it("gives no line when both options are off", () => {
    expect(driveLines({ show_usage: false, show_io: false }, 42, {})).toEqual([]);
  });

  it("shows dashes when the drive or the disks have no reading", () => {
    expect(driveLines({}, null, undefined).map((line) => line.text)).toEqual(["—", "—", "—"]);
  });
});

describe("audio rows", () => {
  it("draws the output then the input, each with its volume or Muted", () => {
    expect(audioRows({ show_output: true, show_input: true }, audio)).toEqual([
      { kind: "OUTPUT", label: "Output", name: "Speakers", text: "35%" },
      { kind: "INPUT", label: "Input", name: "Microphone", text: "Muted" },
    ]);
  });

  it("draws only the enabled device", () => {
    const rows = audioRows({ show_output: false, show_input: true }, audio);
    expect(rows.map((row) => row.kind)).toEqual(["INPUT"]);
  });

  it("shows a dash for a device the snapshot does not hold", () => {
    expect(audioRows({}, [])).toEqual([
      { kind: "OUTPUT", label: "Output", name: "—", text: "—" },
      { kind: "INPUT", label: "Input", name: "—", text: "—" },
    ]);
  });
});

describe("volume", () => {
  it("shows Muted whatever the level when the device is muted", () => {
    expect(formatVolume(80, true)).toBe("Muted");
    expect(formatVolume(null, true)).toBe("Muted");
  });

  it("rounds the volume and shows a dash when it is unknown", () => {
    expect(formatVolume(34.6, false)).toBe("35%");
    expect(formatVolume(null, false)).toBe("—");
  });
});

describe("process rows", () => {
  const processes = {
    cpu: [["chrome.exe", 31.7], ["code.exe", 12], ["idle", 3], ["x.exe", 1], ["y.exe", 0.5], ["z.exe", 0.2]],
    memory: [["code.exe", 1536 * 1048576], ["chrome.exe", 900 * 1048576], ["explorer.exe", 80.4 * 1048576]],
  };

  it("ranks by CPU by default, with percentages, and keeps the count rows", () => {
    expect(processRows({ sort_by: "cpu", count: 3 }, processes)).toEqual([
      { name: "chrome.exe", text: "32%" },
      { name: "code.exe", text: "12%" },
      { name: "idle", text: "3%" },
    ]);
  });

  it("uses the memory list with megabytes when sorted by memory", () => {
    expect(processRows({ sort_by: "memory", count: 2 }, processes)).toEqual([
      { name: "code.exe", text: "1.5 GB" },
      { name: "chrome.exe", text: "900 MB" },
    ]);
  });

  it("reads memory as bytes from the backend, not as megabytes", () => {
    // 7 351 779 328 bytes is about 7 GB: the unit the backend really sends.
    const rows = processRows({ sort_by: "memory", count: 1 }, { memory: [["bf6", 7351779328]] });
    expect(rows).toEqual([{ name: "bf6", text: "6.8 GB" }]);
  });

  it("shows at most the rows the backend sent", () => {
    expect(processRows({ sort_by: "memory", count: 10 }, processes)).toHaveLength(3);
  });

  it("gives no rows without a list", () => {
    expect(processRows({ sort_by: "cpu", count: 5 }, undefined)).toEqual([]);
  });
});

describe("small formatters", () => {
  it("formats megabytes, fan, frames and threads, with dashes for missing values", () => {
    expect(formatMegabytes(512)).toBe("512 MB");
    expect(formatMegabytes(null)).toBe("—");
    expect(formatFan(null)).toBe("—");
    expect(formatFps(59.6)).toBe("60 FPS");
    expect(formatThreads(null)).toBe("—");
    expect(formatThreads(8)).toBe("8");
  });
});

describe("hasLines", () => {
  it("is false when every option of the kind is off", () => {
    expect(hasLines("audio", { show_output: false, show_input: false })).toBe(false);
    expect(hasLines("audio", { show_output: false })).toBe(true);
  });

  it("covers the memory and drive displays", () => {
    expect(hasLines("memory", { show_usage: false, show_used: false, show_speed: false })).toBe(false);
    expect(hasLines("memory", { show_usage: false, show_used: false })).toBe(true);
    expect(hasLines("drive", { show_usage: false, show_io: true })).toBe(true);
  });
});

describe("network lines", () => {
  const network = { down: 2500000, up: 512, address: "192.168.1.20" };

  it("draws the download then the upload, with the arrows' direction", () => {
    expect(networkRates({ show_rates: true }, network)).toEqual([
      { label: "Download", text: "2.5 MB/s", down: true },
      { label: "Upload", text: "512 B/s", down: false },
    ]);
  });

  it("leaves the rates out when their switch is off", () => {
    expect(networkRates({ show_rates: false, show_address: true }, network)).toEqual([]);
  });

  it("shows dashes for rates that are missing", () => {
    expect(networkRates({ show_rates: true }, null).map((rate) => rate.text)).toEqual(["—", "—"]);
  });

  it("gives the local address, or none when the switch is off", () => {
    expect(networkAddress({ show_address: true }, network)).toBe("192.168.1.20");
    expect(networkAddress({ show_address: false }, network)).toBeNull();
  });

  it("shows a dash when the address is unknown, and the switch is on by default", () => {
    expect(networkAddress({}, { down: 0, up: 0, address: null })).toBe("—");
    expect(networkAddress(undefined, undefined)).toBe("—");
  });
});
