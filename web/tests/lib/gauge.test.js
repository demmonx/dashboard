import { describe, expect, it } from "vitest";
import { ARC_LENGTH, fillOffset, gaugeValue } from "../../src/lib/gauge.js";

describe("gaugeValue", () => {
  it("keeps a percentage as it is inside the range", () => {
    expect(gaugeValue(42.5)).toBe(42.5);
  });

  it("clamps values outside 0..100", () => {
    expect(gaugeValue(-5)).toBe(0);
    expect(gaugeValue(130)).toBe(100);
  });

  it("has no value when there is no figure", () => {
    expect(gaugeValue(null)).toBeNull();
    expect(gaugeValue(undefined)).toBeNull();
    expect(gaugeValue(NaN)).toBeNull();
  });
});

describe("fillOffset", () => {
  it("fills the arc in proportion to the percentage", () => {
    expect(fillOffset(0)).toBe(ARC_LENGTH);
    expect(fillOffset(25)).toBe(75);
    expect(fillOffset(100)).toBe(0);
  });

  it("clamps before computing the offset", () => {
    expect(fillOffset(-20)).toBe(ARC_LENGTH);
    expect(fillOffset(250)).toBe(0);
  });

  it("leaves the arc empty when there is no figure", () => {
    expect(fillOffset(null)).toBe(ARC_LENGTH);
  });
});
