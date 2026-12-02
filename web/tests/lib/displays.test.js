import { describe, expect, it } from "vitest";
import {
  clampCount,
  FLAG_LABELS,
  FLAG_OPTIONS,
  KIND_LABELS,
  KINDS,
  newDisplay,
  SOURCE_STYLES,
  STYLE_LABELS,
  titleOf,
  uniqueId,
  USAGE_LABELS,
  USAGE_STYLES,
  usageStyleOf,
} from "../../src/lib/displays.js";

describe("the usage styles", () => {
  it("offers the bar, the percentage, the half gauge and the graph, labelled as the editor shows them", () => {
    expect(USAGE_STYLES).toEqual(["bar", "percent", "gauge", "graph"]);
    expect(USAGE_LABELS).toEqual({ bar: "Bar", percent: "Percentage", gauge: "Half gauge", graph: "Graph" });
  });

  it("keeps a known style and gives the bar for anything else", () => {
    expect(usageStyleOf("gauge")).toBe("gauge");
    expect(usageStyleOf("pie")).toBe("bar");
    expect(usageStyleOf(undefined)).toBe("bar");
    expect(usageStyleOf(null)).toBe("bar");
  });
});

describe("the hardware displays", () => {
  it("gives a processor its usage and three lines on by default", () => {
    expect(newDisplay("processor").options).toEqual({
      show_usage: true,
      show_frequency: true,
      show_temperature: true,
      show_threads: true,
      usage_style: "bar",
    });
  });

  it("gives a graphics card its usage and four lines on by default", () => {
    expect(newDisplay("graphics").options).toEqual({
      show_usage: true,
      show_frequency: true,
      show_temperature: true,
      show_fan: true,
      show_fps: true,
      usage_style: "bar",
    });
  });

  it("gives every usage a bar by default, and keeps the style it is given", () => {
    for (const kind of ["processor", "graphics", "memory", "drive"]) {
      expect(newDisplay(kind).options.usage_style).toBe("bar");
      for (const style of ["percent", "gauge", "graph"]) {
        expect(newDisplay(kind, { usage_style: style }).options.usage_style).toBe(style);
      }
    }
  });

  it("falls back to the bar for a style it does not know", () => {
    expect(newDisplay("memory", { usage_style: "pie" }).options.usage_style).toBe("bar");
  });

  it("gives the audio no usage style, since it has no usage", () => {
    expect(newDisplay("audio").options).not.toHaveProperty("usage_style");
  });

  it("can switch the usage of a processor or a graphics card off", () => {
    expect(newDisplay("processor", { show_usage: false }).options.show_usage).toBe(false);
    expect(newDisplay("graphics", { show_usage: false }).options.show_usage).toBe(false);
  });

  it("gives a memory display its usage and used/total on by default", () => {
    expect(newDisplay("memory").options).toEqual({
      show_usage: true,
      show_used: true,
      show_speed: true,
      usage_style: "bar",
    });
  });

  it("gives a drive display C: and its usage and rates on by default", () => {
    expect(newDisplay("drive").options).toEqual({
      drive: "C:",
      show_usage: true,
      show_io: true,
      usage_style: "bar",
    });
  });

  it("keeps the drive and the options it is given", () => {
    expect(newDisplay("drive", { drive: "D:", show_io: false }).options).toEqual({
      drive: "D:",
      show_usage: true,
      show_io: false,
      usage_style: "bar",
    });
  });

  it("titles the memory and drive displays", () => {
    expect(titleOf({ kind: "memory" })).toBe("Memory (RAM)");
    expect(titleOf({ kind: "drive" })).toBe("Drive");
    expect(titleOf({ kind: "network" })).toBe("Network");
  });

  it("gives audio its output and input on by default", () => {
    expect(newDisplay("audio").options).toEqual({ show_output: true, show_input: true });
  });

  it("gives the processes the CPU sort and five rows by default", () => {
    expect(newDisplay("processes").options).toEqual({ sort_by: "cpu", count: 5 });
  });

  it("keeps the options it is given", () => {
    expect(newDisplay("processor", { show_threads: false }).options.show_threads).toBe(false);
    expect(newDisplay("audio", { show_input: false }).options).toEqual({ show_output: true, show_input: false });
    expect(newDisplay("processes", { sort_by: "memory", count: 8 }).options).toEqual({
      sort_by: "memory",
      count: 8,
    });
  });

  it("falls back to CPU sorting for an unknown sort", () => {
    expect(newDisplay("processes", { sort_by: "name" }).options.sort_by).toBe("cpu");
  });

  it("titles each hardware display", () => {
    expect(titleOf({ kind: "processor" })).toBe("Processor");
    expect(titleOf({ kind: "graphics" })).toBe("Graphics card");
    expect(titleOf({ kind: "audio" })).toBe("Audio");
    expect(titleOf({ kind: "processes" })).toBe("Top processes");
    expect(KIND_LABELS.processes).toBe("Top processes");
  });
});

describe("clampCount", () => {
  it("keeps the count between 1 and 10", () => {
    expect(clampCount(0)).toBe(1);
    expect(clampCount(42)).toBe(10);
    expect(clampCount(7)).toBe(7);
  });

  it("rounds a count and gives the default for a missing one", () => {
    expect(clampCount("3.6")).toBe(4);
    expect(clampCount(undefined)).toBe(5);
    expect(clampCount("")).toBe(5);
    expect(clampCount("many")).toBe(5);
  });
});

describe("newDisplay", () => {
  it("starts a metric in the first shape its source offers", () => {
    expect(newDisplay("metric", { source: "gpu" })).toMatchObject({
      kind: "metric",
      source: "gpu",
      style: "percent",
    });
  });

  it("gives a drive display its drive", () => {
    expect(newDisplay("metric", { source: "disk", drive: "D:" }).options).toEqual({ drive: "D:" });
  });

  it("creates a forecast in hourly mode by default", () => {
    expect(newDisplay("forecast", { place: "Lyon" }).options).toEqual({ place: "Lyon", mode: "hourly" });
  });

  it("refuses an unknown kind", () => {
    expect(() => newDisplay("toaster")).toThrow();
  });
});

describe("uniqueId", () => {
  it("builds a readable identifier from the kind and the source", () => {
    expect(uniqueId({ kind: "metric", source: "cpu", style: "bar" }, new Set())).toBe("metric_cpu_bar");
  });

  it("adds a counter when the identifier is taken", () => {
    const taken = new Set(["metric_cpu_bar"]);
    expect(uniqueId({ kind: "metric", source: "cpu", style: "bar" }, taken)).toBe("metric_cpu_bar_2");
  });

  it("starts with a letter, as the server requires", () => {
    expect(uniqueId({ kind: "feed" }, new Set())).toBe("feed");
  });
});

describe("the catalogue of displays", () => {
  it("offers at least one shape for each source", () => {
    for (const styles of Object.values(SOURCE_STYLES)) {
      expect(styles.length).toBeGreaterThan(0);
    }
    expect(KINDS).toEqual([
      "metric",
      "feed",
      "weather",
      "forecast",
      "processor",
      "graphics",
      "memory",
      "drive",
      "network",
      "audio",
      "processes",
    ]);
  });

  it("labels every kind", () => {
    for (const kind of KINDS) {
      expect(KIND_LABELS[kind]).toBeTruthy();
    }
  });

  it("titles a display after what it shows", () => {
    expect(titleOf({ kind: "metric", source: "ram" })).toBe("Memory");
    expect(titleOf({ kind: "feed" })).toBe("News feed");
  });
});

describe("the half-circle gauge style", () => {
  it("is offered for the percentage sources only", () => {
    for (const source of ["cpu", "gpu", "ram"]) {
      expect(SOURCE_STYLES[source]).toContain("gauge");
    }
    for (const source of ["disk", "network", "disk_io"]) {
      expect(SOURCE_STYLES[source]).not.toContain("gauge");
    }
  });

  it("has the same offer as the percentage style for each percentage source", () => {
    for (const source of ["cpu", "gpu", "ram"]) {
      expect(SOURCE_STYLES[source]).toContain("percent");
    }
  });

  it("is labelled for the style menu", () => {
    expect(STYLE_LABELS.gauge).toBe("Half gauge");
  });

  it("is not the default shape of a new display", () => {
    expect(newDisplay("metric", { source: "cpu" }).style).toBe("percent");
  });
});

describe("network display", () => {
  it("gives a network display its rates and local address on by default", () => {
    expect(newDisplay("network").options).toEqual({ show_rates: true, show_address: true });
  });

  it("keeps the switches it is given, and has no usage style", () => {
    expect(newDisplay("network", { show_rates: false, show_address: true }).options)
      .toEqual({ show_rates: false, show_address: true });
  });

  it("is listed with its own switches in the form", () => {
    expect(FLAG_OPTIONS.network).toEqual(["show_rates", "show_address"]);
    expect(FLAG_OPTIONS.memory).toContain("show_speed");
    expect(FLAG_LABELS.show_rates).toBe("Download and upload");
  });
});
