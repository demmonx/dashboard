import { describe, expect, it } from "vitest";
import {
  ageLabel,
  clamp,
  clockOf,
  formatDegrees,
  formatGibibytes,
  formatMegahertz,
  formatPercent,
  formatRate,
  formatTemperature,
} from "../../src/lib/format.js";

describe("formatPercent", () => {
  it("rounds to a whole percentage", () => {
    expect(formatPercent(42.6)).toBe("43%");
  });
  it("shows a dash for a missing value, never a zero", () => {
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(undefined)).toBe("—");
  });
  it("keeps zero as zero", () => {
    expect(formatPercent(0)).toBe("0%");
  });
});

describe("formatRate", () => {
  it("uses the largest unit that fits", () => {
    expect(formatRate(1_500_000)).toBe("1.5 MB/s");
    expect(formatRate(750_000)).toBe("750 KB/s");
    expect(formatRate(2_000_000_000)).toBe("2.0 GB/s");
  });
  it("keeps whole numbers for large values", () => {
    expect(formatRate(12_000_000)).toBe("12 MB/s");
  });
  it("shows bytes for small rates", () => {
    expect(formatRate(120)).toBe("120 B/s");
  });
  it("shows a dash when there is no reading", () => {
    expect(formatRate(null)).toBe("—");
  });
});

describe("other formats", () => {
  it("writes memory in gibibytes", () => {
    expect(formatGibibytes(8 * 1024 ** 3)).toBe("8.0 GB");
    expect(formatGibibytes(null)).toBe("—");
  });
  it("switches to gigahertz from 1000 MHz", () => {
    expect(formatMegahertz(4640)).toBe("4.64 GHz");
    expect(formatMegahertz(800)).toBe("800 MHz");
    expect(formatMegahertz(null)).toBe("—");
  });
  it("writes temperatures and degrees", () => {
    expect(formatTemperature(38.4)).toBe("38 °C");
    expect(formatDegrees(12.6)).toBe("13°");
    expect(formatTemperature(null)).toBe("—");
  });
  it("keeps a value inside a range", () => {
    expect(clamp(140, 0, 100)).toBe(100);
    expect(clamp(-3, 0, 100)).toBe(0);
    expect(clamp(40, 0, 100)).toBe(40);
  });
  it("labels the time axis of a graph in seconds, then minutes", () => {
    expect(ageLabel(0)).toBe("now");
    expect(ageLabel(-40)).toBe("-40 s");
    expect(ageLabel(-600)).toBe("-10 min");
  });
  it("reads the clock of a forecast time", () => {
    expect(clockOf("2026-12-02T14:00")).toBe("14:00");
  });
});
