import { describe, expect, it } from "vitest";
import {
  blankFields,
  displayArgs,
  fieldsOf,
  isEditable,
  optionProblem,
  optionsFrom,
} from "../../src/lib/displayFields.js";

describe("which kinds can be edited", () => {
  it("offers the options of the hardware and data kinds, not the plain metric", () => {
    expect(isEditable("processor")).toBe(true);
    expect(isEditable("processes")).toBe(true);
    expect(isEditable("forecast")).toBe(true);
    expect(isEditable("metric")).toBe(false);
  });
});

describe("fields of a display", () => {
  it("reads the options of a processor, and takes the defaults for the missing ones", () => {
    const fields = fieldsOf("processor", { show_usage: true, show_frequency: false, usage_style: "gauge" });
    expect(fields.flags).toMatchObject({ show_usage: true, show_frequency: false, show_temperature: true });
    expect(fields.usage_style).toBe("gauge");
  });

  it("falls back to the bar and to five processes when the options are unusable", () => {
    const fields = fieldsOf("processes", { sort_by: "nonsense", count: 99 });
    expect(fields.sort_by).toBe("cpu");
    expect(fields.processes).toBe(10);
    expect(fieldsOf("processor", { usage_style: "pie" }).usage_style).toBe("bar");
  });

  it("starts from the defaults of a new display", () => {
    expect(blankFields()).toMatchObject({ drive: "C:", processes: 5, usage_style: "bar" });
  });
});

describe("options built from the fields", () => {
  it("keeps only the options of the kind", () => {
    const options = optionsFrom("processes", { ...blankFields(), processes: "7", sort_by: "memory" });
    expect(options).toEqual({ sort_by: "memory", count: 7 });
  });

  it("uses the headlines count for a feed and the processes count for processes", () => {
    expect(displayArgs("feed", { ...blankFields(), headlines: "3" }).count).toBe(3);
    expect(displayArgs("processes", { ...blankFields(), processes: "4", headlines: "9" }).count).toBe(4);
  });

  it("turns the flags off when they are unticked", () => {
    const fields = blankFields();
    fields.flags.show_fan = false;
    expect(optionsFrom("graphics", fields)).toMatchObject({ show_fan: false, show_fps: true });
  });
});

describe("validation", () => {
  it("refuses an empty drive", () => {
    expect(optionProblem("drive", { ...blankFields(), drive: "  " })).toMatch(/drive/);
  });

  it("refuses a process count outside 1 to 10", () => {
    expect(optionProblem("processes", { ...blankFields(), processes: "0" })).toMatch(/from 1 to 10/);
    expect(optionProblem("processes", { ...blankFields(), processes: "2.5" })).toMatch(/from 1 to 10/);
    expect(optionProblem("processes", { ...blankFields(), processes: "10" })).toBe("");
  });

  it("refuses a feed or a place when there is none to choose", () => {
    expect(optionProblem("feed", { ...blankFields(), feed: "" })).toMatch(/feed/);
    expect(optionProblem("weather", { ...blankFields(), place: "" })).toMatch(/place/);
  });
});
