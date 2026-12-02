// Number formatting for the displays. Pure functions: they take a value (or null when
// the dashboard has no figure) and return the text to show, so that they can be tested
// without a browser. A missing value is always a dash, never a zero.

const DASH = "—";

export function formatPercent(value) {
  return value == null ? DASH : `${Math.round(value)}%`;
}

// A rate in bytes per second, with the largest unit that fits, like the USB screen.
export function formatRate(bytesPerSecond) {
  if (bytesPerSecond == null) return DASH;
  const units = [["GB/s", 1e9], ["MB/s", 1e6], ["KB/s", 1e3]];
  for (const [unit, size] of units) {
    if (bytesPerSecond >= size) {
      const amount = bytesPerSecond / size;
      return `${amount.toFixed(amount >= 10 ? 0 : 1)} ${unit}`;
    }
  }
  return `${Math.round(bytesPerSecond)} B/s`;
}

// Gibibytes ("GB" on the screen means 1024 cubed bytes, as in Windows).
export function formatGibibytes(bytes) {
  if (bytes == null) return DASH;
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
}

export function formatMegahertz(mhz) {
  if (mhz == null) return DASH;
  return mhz >= 1000 ? `${(mhz / 1000).toFixed(2)} GHz` : `${Math.round(mhz)} MHz`;
}

export function formatTemperature(celsius) {
  return celsius == null ? DASH : `${Math.round(celsius)} °C`;
}

export function formatDegrees(value) {
  return value == null ? DASH : `${Math.round(value)}°`;
}

// A value kept inside a range, for bars and gauges.
export function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

// The label of a point of a graph's time axis, given in seconds before now: "now", then
// seconds for a short window, minutes for a long one.
export function ageLabel(seconds) {
  if (seconds === 0) return "now";
  if (Math.abs(seconds) < 120) return `${Math.round(seconds)} s`;
  return `${Math.round(seconds / 60)} min`;
}

// "14:00" from an ISO-like text "2026-12-02T14:00" (the forecast's local times).
export function clockOf(isoText) {
  return isoText.slice(11, 16);
}
