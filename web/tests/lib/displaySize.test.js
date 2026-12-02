import { describe, expect, it } from "vitest";
import { requiredSize, isSizedKind } from "../../src/lib/displaySize.js";

const ALL_ON = { show_usage: true, show_frequency: true, show_temperature: true, show_threads: true };

describe("requiredSize", () => {
  it("gives a processor with all its lines a row more than the base", () => {
    // Four lines: the base of 3 plus half a row for each of the two lines beyond the first two.
    expect(requiredSize({ kind: "processor", options: { ...ALL_ON, usage_style: "bar" } })).toEqual({ w: 4, h: 4 });
  });

  it("keeps a processor with one line at the base height", () => {
    const options = { show_usage: true, show_frequency: false, show_temperature: false, show_threads: false };
    expect(requiredSize({ kind: "processor", options })).toEqual({ w: 4, h: 3 });
  });

  it("makes a card one row taller for a half gauge", () => {
    const bar = requiredSize({ kind: "processor", options: { ...ALL_ON, usage_style: "bar" } });
    const gauge = requiredSize({ kind: "processor", options: { ...ALL_ON, usage_style: "gauge" } });
    expect(gauge.h).toBe(bar.h + 1);
  });

  it("ignores the usage style when the usage is hidden", () => {
    // Three lines left (4 - 1 for the usage): the base plus one row, with no extra row for the graph.
    const options = { ...ALL_ON, show_usage: false, usage_style: "graph" };
    expect(requiredSize({ kind: "processor", options }).h).toBe(4);
  });

  it("sizes the processes card by the number of rows it shows", () => {
    expect(requiredSize({ kind: "processes", options: { count: 10, sort_by: "cpu" } })).toEqual({ w: 4, h: 5 });
  });

  it("returns null for a kind whose size is not computed", () => {
    expect(requiredSize({ kind: "feed", options: {} })).toBeNull();
    expect(isSizedKind("weather")).toBe(false);
  });
});
