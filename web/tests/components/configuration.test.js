import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import Configuration from "../../src/components/settings/Configuration.jsx";
import {
  colorError,
  colourErrors,
  hslToHex,
  greyscale,
  hueAt,
  resetColours,
  setColor,
  swatchOf,
  NEUTRALS,
  WHEEL_COLOURS,
} from "../../src/lib/configuration.js";

// A catalog with the same palette shape as usb_catalog.describe() (name, label, default).
const CATALOG = {
  palette: [
    { name: "bg", label: "Background", default: "#0a0e11" },
    { name: "accent", label: "Accent", default: "#ff6b1a" },
  ],
};

function documentWith(extra = {}) {
  return { version: 1, colors: { bg: "#112233", accent: "#445566" }, hotkeys: {}, web: {}, pages: [], ...extra };
}

describe("colours", () => {
  it("accepts only #rrggbb", () => {
    expect(colorError("#A1b2C3")).toBeNull();
    expect(colorError("navy")).toMatch(/#rrggbb/);
    expect(colorError("#abc")).toMatch(/#rrggbb/);
  });

  it("shows a colour the colour input can hold, and falls back for the others", () => {
    expect(swatchOf("#ABC", "#000000")).toBe("#aabbcc");
    expect(swatchOf("#A1B2C3", "#000000")).toBe("#a1b2c3");
    expect(swatchOf("navy", "#0a0e11")).toBe("#0a0e11");
  });

  it("stores a valid colour in lowercase and refuses the others", () => {
    expect(setColor(documentWith(), "bg", "#FF0000").document.colors.bg).toBe("#ff0000");
    expect(setColor(documentWith(), "bg", "red").error).toMatch(/#rrggbb/);
  });

  it("never changes the document it is given", () => {
    const doc = documentWith();
    setColor(doc, "bg", "#ffffff");
    expect(doc.colors.bg).toBe("#112233");
  });

  it("puts every colour back to the catalog defaults, and keeps the rest of the document", () => {
    const doc = documentWith({ web: { refresh_seconds: 5 } });
    const result = resetColours(doc, CATALOG).document;
    expect(result.colors).toEqual({ bg: "#0a0e11", accent: "#ff6b1a" });
    expect(result.web).toEqual({ refresh_seconds: 5 });
  });

  it("reports a colour of the document that is not #rrggbb, named for its label", () => {
    expect(colourErrors({ colors: { bg: "#112233", accent: "navy" } }, CATALOG))
      .toEqual(['colour "Accent": "navy" is not a colour written as #rrggbb']);
    expect(colourErrors({ colors: { bg: "#112233", accent: "#445566" } }, CATALOG)).toEqual([]);
  });
});

describe("the Configuration view", () => {
  it("draws the colours with their labels and the buttons", () => {
    const html = renderToStaticMarkup(createElement(Configuration, {
      settings: documentWith(),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
    }));
    expect(html).toContain("Background");
    expect(html).toContain("Reset colours");
    // Changes are saved as they are made: there is no save button any more.
    expect(html).not.toContain("Save the configuration");
  });
});

describe("the colour ring", () => {
  it("converts hues to hex colours", () => {
    expect(hslToHex(0, 100, 50)).toBe("#ff0000");
    expect(hslToHex(120, 100, 50)).toBe("#00ff00");
    expect(hslToHex(240, 100, 50)).toBe("#0000ff");
  });

  it("offers twelve colours, all valid #rrggbb values", () => {
    expect(WHEEL_COLOURS).toHaveLength(12);
    for (const colour of WHEEL_COLOURS) expect(colour).toMatch(/^#[0-9a-f]{6}$/);
    expect(new Set(WHEEL_COLOURS).size).toBe(12);
  });
});

describe("the hue of a point of the ring", () => {
  it("is 0 at the top, then turns clockwise", () => {
    expect(hueAt(0, -1)).toBeCloseTo(0);
    expect(hueAt(1, 0)).toBeCloseTo(90);
    expect(hueAt(0, 1)).toBeCloseTo(180);
    expect(hueAt(-1, 0)).toBeCloseTo(270);
  });
});

describe("the neutral row", () => {
  it("runs from white to black through the greys", () => {
    expect(greyscale(3)).toEqual(["#ffffff", "#7f7f7f", "#000000"]);
    expect(NEUTRALS[0]).toBe("#ffffff");
    expect(NEUTRALS[NEUTRALS.length - 1]).toBe("#000000");
    expect(NEUTRALS).toHaveLength(9);
  });
});
