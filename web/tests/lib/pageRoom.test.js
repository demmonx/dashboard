import { describe, expect, it } from "vitest";
import { GRID_MARGIN, bottomOf, roomAtEnd, visibleRows } from "../../src/lib/pageRoom.js";
import { newDisplay } from "../../src/lib/displays.js";

describe("bottomOf", () => {
  it("is 0 for an empty page", () => {
    expect(bottomOf([])).toBe(0);
  });

  it("is the largest y plus h, not the last item in the list", () => {
    const items = [
      { x: 0, y: 0, w: 4, h: 3 },
      { x: 4, y: 5, w: 4, h: 2 },
      { x: 8, y: 1, w: 4, h: 6 },
    ];
    expect(bottomOf(items)).toBe(7);
  });
});

describe("roomAtEnd", () => {
  const rows = 20;
  const cols = 12;

  it("places the block at the left edge, below the lowest item", () => {
    const items = [{ x: 4, y: 0, w: 4, h: 3 }, { x: 0, y: 2, w: 4, h: 4 }];
    expect(roomAtEnd(items, { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 0, y: 6, w: 4, h: 3 });
  });

  it("starts at row 0 on an empty page", () => {
    expect(roomAtEnd([], { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 0, y: 0, w: 4, h: 3 });
  });

  it("accepts a block whose bottom is exactly on the last visible row", () => {
    const items = [{ x: 0, y: 0, w: 12, h: 17 }];
    expect(roomAtEnd(items, { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 0, y: 17, w: 4, h: 3 });
  });

  it("returns null when the block would end below the visible rows", () => {
    const items = [{ x: 0, y: 0, w: 12, h: 18 }];
    expect(roomAtEnd(items, { w: 4, h: 3 }, { rows, cols })).toBeNull();
  });

  it("returns null when the block is wider than the columns (a phone has one)", () => {
    expect(roomAtEnd([], { w: 4, h: 3 }, { rows, cols: 1 })).toBeNull();
  });
});

describe("visibleRows", () => {
  const pitch = 40 + GRID_MARGIN;

  it("counts only the rows that are entirely visible", () => {
    // 13 rows end 13 * 52 - 12 = 664 px below the top: they fit in 700 px, 14 rows (716) do not.
    expect(visibleRows(800, 100, pitch)).toBe(13);
  });

  it("counts a row that ends exactly on the bottom edge", () => {
    // 10 rows take 10 * 52 - 12 = 508 px.
    expect(visibleRows(508 + 100, 100, pitch)).toBe(10);
    expect(visibleRows(507 + 100, 100, pitch)).toBe(9);
  });

  it("is 0 when the grid starts below the window", () => {
    expect(visibleRows(50, 100, pitch)).toBe(0);
  });

  it("is 0 for unusable numbers", () => {
    expect(visibleRows(NaN, 0, pitch)).toBe(0);
    expect(visibleRows(800, 0, 0)).toBe(0);
  });
});

describe("the widget added by the top bar", () => {
  it("is a processor with its default options (every flag on, bar usage)", () => {
    const display = newDisplay("processor", {});
    expect(display.kind).toBe("processor");
    expect(Object.values(display.options).every((value) => value === true || value === "bar")).toBe(true);
    expect(display.options.usage_style).toBe("bar");
    expect(display.options.show_usage).toBe(true);
  });
});
