// The text of the hardware displays (processor, graphics card, audio, top processes):
// which lines a card draws and what each one shows. Pure functions, so they are tested
// without a browser. A missing value is a dash, as in format.js, never a zero, and an
// option that is off removes its line so that the lines below move up.

import { FLAG_OPTIONS, clampCount, usageStyleOf } from "./displays.js";
import { formatGibibytes, formatMegahertz, formatPercent, formatRate, formatTemperature } from "./format.js";

const DASH = "—";

// The usage line of a card. It is flagged so that the card draws it as a bar rather than
// as a text row, and `percent` keeps the raw value for that bar (null when unknown).
function usageLine(percent) {
  return { label: "Usage", text: formatPercent(percent ?? null), usage: true, percent: percent ?? null };
}

// The metric whose /history values a card's graph reads. The drive has none: the API keeps
// no history of the drive's usage, so a drive card cannot draw its usage as a graph.
export const HISTORY_SOURCES = { processor: "cpu", graphics: "gpu", memory: "ram" };

// How a card draws its usage: the style the user chose and the metric its graph reads. A
// graph with no history falls back to the bar, which needs no history, so it always works.
export function usageViewOf(kind, options) {
  const metric = HISTORY_SOURCES[kind] ?? null;
  const style = usageStyleOf(options?.usage_style);
  return { style: style === "graph" && metric === null ? "bar" : style, metric };
}

// An option is on unless it is explicitly false (a missing one keeps its default, on).
export function isOn(options, key) {
  return options?.[key] !== false;
}

// Megabytes as "512 MB", or "1.5 GB" from 1024 MB on, as the task manager shows them.
export function formatMegabytes(megabytes) {
  if (megabytes == null) return DASH;
  return megabytes >= 1024 ? `${(megabytes / 1024).toFixed(1)} GB` : `${Math.round(megabytes)} MB`;
}

// The graphics card's fan is in revolutions per minute (the backend reports RPM).
export function formatFan(rpm) {
  return rpm == null ? DASH : `${Math.round(rpm)} RPM`;
}

export function formatFps(fps) {
  return fps == null ? DASH : `${Math.round(fps)} FPS`;
}

// The RAM's configured speed in mega-transfers per second, as "6000 MT/s".
export function formatSpeed(speed) {
  return speed == null ? DASH : `${Math.round(speed)} MT/s`;
}

export function formatThreads(threads) {
  return threads == null ? DASH : String(threads);
}

// The volume of a device, or "Muted" whatever its level when the device is muted.
export function formatVolume(volume, muted) {
  if (muted) return "Muted";
  return volume == null ? DASH : `${Math.round(volume)}%`;
}

// The lines of the processor card, in the order the USB screen shows them.
export function processorLines(options, cpu) {
  const lines = [];
  if (isOn(options, "show_usage")) lines.push(usageLine(cpu?.usage));
  if (isOn(options, "show_frequency")) lines.push({ label: "Frequency", text: formatMegahertz(cpu?.mhz) });
  if (isOn(options, "show_temperature")) lines.push({ label: "Temperature", text: formatTemperature(cpu?.temperature) });
  if (isOn(options, "show_threads")) lines.push({ label: "Threads", text: formatThreads(cpu?.threads) });
  return lines;
}

// The lines of the graphics card card: usage, frequency, temperature, fan and frames per second.
export function graphicsLines(options, gpu) {
  const lines = [];
  if (isOn(options, "show_usage")) lines.push(usageLine(gpu?.usage));
  if (isOn(options, "show_frequency")) lines.push({ label: "Frequency", text: formatMegahertz(gpu?.mhz) });
  if (isOn(options, "show_temperature")) lines.push({ label: "Temperature", text: formatTemperature(gpu?.temperature) });
  if (isOn(options, "show_fan")) lines.push({ label: "Fan", text: formatFan(gpu?.fan) });
  if (isOn(options, "show_fps")) lines.push({ label: "Frames per second", text: formatFps(gpu?.fps) });
  return lines;
}

// The lines of the memory card: the usage in percent, then "used / total" in gibibytes, then
// the speed. The snapshot gives the RAM in bytes, so formatGibibytes turns them into "GB".
// The speed is not in the snapshot: it is read once at start-up and passed in as `speed`
// (MT/s, null while unknown).
export function memoryLines(options, ram, speed = null) {
  const lines = [];
  if (isOn(options, "show_usage")) lines.push(usageLine(ram?.percent));
  if (isOn(options, "show_used")) {
    const used = formatGibibytes(ram?.used ?? null);
    const total = formatGibibytes(ram?.total ?? null);
    lines.push({ label: "Used / total", text: `${used} / ${total}` });
  }
  if (isOn(options, "show_speed")) lines.push({ label: "Speed", text: formatSpeed(speed) });
  return lines;
}

// The download and upload rates of the network card, each with the arrow the card draws
// (`down` is true for the download). Missing rates show a dash; off gives no rate at all.
export function networkRates(options, network) {
  if (!isOn(options, "show_rates")) return [];
  return [
    { label: "Download", text: formatRate(network?.down ?? null), down: true },
    { label: "Upload", text: formatRate(network?.up ?? null), down: false },
  ];
}

// This computer's local address, shown under the card's title; null when it is switched off.
export function networkAddress(options, network) {
  if (!isOn(options, "show_address")) return null;
  return network?.address || DASH;
}

// The lines of the drive card: the percentage of the drive in use (asked to the API, so
// passed in as `percent`), then the read and write rates of the disks from the snapshot.
export function driveLines(options, percent, diskIo) {
  const lines = [];
  if (isOn(options, "show_usage")) lines.push(usageLine(percent));
  if (isOn(options, "show_io")) {
    lines.push({ label: "Read", text: formatRate(diskIo?.read ?? null) });
    lines.push({ label: "Write", text: formatRate(diskIo?.write ?? null) });
  }
  return lines;
}

// One row per enabled audio device (output first, then input). The snapshot holds the
// two devices in that order; a device that is missing shows a dash.
export function audioRows(options, audio) {
  const devices = Array.isArray(audio) ? audio : [];
  const sides = [
    { key: "show_output", kind: "OUTPUT", label: "Output" },
    { key: "show_input", kind: "INPUT", label: "Input" },
  ];
  return sides
    .filter((side) => isOn(options, side.key))
    .map((side) => {
      const device = devices.find((item) => item?.kind === side.kind) || null;
      return {
        kind: side.kind,
        label: side.label,
        name: device?.name || DASH,
        text: formatVolume(device?.volume ?? null, device?.muted === true),
      };
    });
}

// The top processes, ranked by the backend: the first `count` rows of the chosen list.
// CPU values are percentages; memory values arrive in BYTES (the backend's unit, from
// psutil), so they are converted to megabytes before being formatted.
export function processRows(options, processes) {
  const sortBy = options?.sort_by === "memory" ? "memory" : "cpu";
  const count = clampCount(options?.count);
  const list = Array.isArray(processes?.[sortBy]) ? processes[sortBy] : [];
  return list.slice(0, count).map(([name, value]) => ({
    name: String(name),
    text: sortBy === "memory" ? formatMegabytes(value / BYTES_PER_MEGABYTE) : formatPercent(value),
  }));
}

const BYTES_PER_MEGABYTE = 1024 * 1024;

// Whether a display's options leave at least one line to draw (used for a notice).
export function hasLines(kind, options) {
  return FLAG_OPTIONS[kind].some((key) => isOn(options, key));
}
