import { describe, expect, it } from "vitest";
import { nextDays, nextHours, ratesOf, valueOf } from "../../src/lib/metrics.js";

const snapshot = {
  cpu: { usage: 12.5 },
  gpu: { usage: null },
  ram: { percent: 40 },
  network: { down: 1_500_000, up: 750_000 },
  disk_io: { read: null, write: 2_000 },
};

describe("valueOf", () => {
  it("reads the percentage of each source", () => {
    expect(valueOf("cpu", snapshot)).toBe(12.5);
    expect(valueOf("ram", snapshot)).toBe(40);
  });
  it("gives null for a missing figure or a missing snapshot", () => {
    expect(valueOf("gpu", snapshot)).toBeNull();
    expect(valueOf("cpu", null)).toBeNull();
    expect(valueOf("disk", snapshot)).toBeNull();
  });
});

describe("ratesOf", () => {
  it("labels download and upload", () => {
    expect(ratesOf("network", snapshot)).toEqual([
      { label: "Download", value: 1_500_000 },
      { label: "Upload", value: 750_000 },
    ]);
  });
  it("keeps a missing rate as null", () => {
    expect(ratesOf("disk_io", snapshot)[0].value).toBeNull();
  });
});

describe("nextHours", () => {
  // Local times 14:00, 15:00... at UTC+1: the browser's "now" is 13:20 UTC, which is 14:20 there.
  const answer = {
    utc_offset_seconds: 3600,
    hourly: {
      time: ["2026-12-02T13:00", "2026-12-02T14:00", "2026-12-02T15:00", "2026-12-02T16:00",
        "2026-12-02T17:00", "2026-12-02T18:00", "2026-12-02T19:00"],
      temperature_2m: [1, 2, 3, 4, 5, 6, 7],
      precipitation_probability: [10, 20, 30, 40, 50, 60, 70],
    },
  };
  const now = Date.parse("2026-12-02T13:20:00Z");

  it("starts at the current local hour and steps every three hours", () => {
    const columns = nextHours(answer, now, 3);
    expect(columns.map((column) => column.time)).toEqual(["14:00", "17:00"]);
    expect(columns[1]).toEqual({ time: "17:00", temperature: 5, rain: 50 });
  });

  it("gives nothing when the answer has no hours", () => {
    expect(nextHours({}, now, 3)).toEqual([]);
  });

  it("gives nothing when every hour is in the past", () => {
    expect(nextHours(answer, Date.parse("2026-12-03T10:00:00Z"), 3)).toEqual([]);
  });
});

describe("nextDays", () => {
  const answer = {
    daily: {
      time: ["2026-12-02", "2026-12-03", "2026-12-04"],
      temperature_2m_max: [9, 10, 11],
      temperature_2m_min: [1, 2, 3],
      precipitation_probability_max: [0, 30, 60],
    },
  };

  it("gives one entry per day, at most the count asked", () => {
    expect(nextDays(answer, 2)).toEqual([
      { day: "2026-12-02", high: 9, low: 1, rain: 0 },
      { day: "2026-12-03", high: 10, low: 2, rain: 30 },
    ]);
  });

  it("gives nothing for a malformed answer", () => {
    expect(nextDays({ daily: {} }, 3)).toEqual([]);
  });
});
