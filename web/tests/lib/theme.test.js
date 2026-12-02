import { describe, expect, it } from "vitest";
import { COLOUR_NAMES, paletteVars } from "../../src/lib/theme.js";

describe("paletteVars", () => {
  it("maps every colour name of the palette to its CSS variable", () => {
    const colors = Object.fromEntries(COLOUR_NAMES.map((name) => [name, "#123456"]));
    const vars = paletteVars(colors);
    expect(Object.keys(vars).sort()).toEqual(COLOUR_NAMES.map((name) => `--${name}`).sort());
    expect(vars["--bg"]).toBe("#123456");
  });

  it("includes the warning colour, which the stylesheet also defines", () => {
    expect(paletteVars({ warning: "#f2c14e" })).toEqual({ "--warning": "#f2c14e" });
  });

  it("keeps only valid #rrggbb values", () => {
    expect(paletteVars({ bg: "#0A0E11", accent: "navy", cyan: "#abc", muted: "#8fa3af" }))
      .toEqual({ "--bg": "#0A0E11", "--muted": "#8fa3af" });
  });

  it("ignores names that are not colours of the palette", () => {
    expect(paletteVars({ panel: "#000000", bg: "#111111" })).toEqual({ "--bg": "#111111" });
  });

  it("gives nothing when there are no colours, or they are not an object", () => {
    expect(paletteVars(undefined)).toEqual({});
    expect(paletteVars(null)).toEqual({});
    expect(paletteVars("#000000")).toEqual({});
  });
});
