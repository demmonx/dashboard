import { describe, expect, it } from "vitest";
import { formatClock, formatDate, pageTitle } from "../../src/lib/clock.js";

describe("formatClock", () => {
  it("writes the local time as HH:MM:SS on 24 hours, with leading zeros", () => {
    expect(formatClock(new Date(2026, 0, 1, 9, 5, 3))).toBe("09:05:03");
    expect(formatClock(new Date(2026, 0, 1, 23, 59, 59))).toBe("23:59:59");
    expect(formatClock(new Date(2026, 0, 1, 0, 0, 0))).toBe("00:00:00");
  });
});

describe("pageTitle", () => {
  it("names the PC once its name is known", () => {
    expect(pageTitle("DESKTOP-42")).toBe("Dashboard - DESKTOP-42");
  });

  it("is Dashboard alone until the name is known, or when it is empty", () => {
    expect(pageTitle("")).toBe("Dashboard");
    expect(pageTitle("   ")).toBe("Dashboard");
    expect(pageTitle(undefined)).toBe("Dashboard");
    expect(pageTitle(null)).toBe("Dashboard");
  });
});

describe("the clock in a chosen zone", () => {
  it("shows the time of the zone, whatever the device's own zone is", () => {
    const instant = new Date("2026-01-15T12:00:00Z");
    expect(formatClock(instant, "UTC")).toBe("12:00:00");
    expect(formatClock(instant, "Asia/Tokyo")).toBe("21:00:00");
    expect(formatClock(instant, "America/New_York")).toBe("07:00:00");
  });

  it("gives the date with its weekday, in the zone", () => {
    expect(formatDate(new Date("2026-01-15T23:30:00Z"), "UTC")).toBe("Thu 15 Jan 2026");
    expect(formatDate(new Date("2026-01-15T23:30:00Z"), "Asia/Tokyo")).toBe("Fri 16 Jan 2026");
  });

  it("falls back on the device's zone for an unknown zone name", () => {
    expect(formatClock(new Date(2026, 0, 1, 9, 5, 3), "Not/AZone")).toBe("09:05:03");
  });
});
