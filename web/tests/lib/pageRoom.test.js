import { describe, expect, it } from "vitest";
import { GRID_MARGIN, roomOnPage, visibleRows } from "../../src/lib/pageRoom.js";
import { newDisplay } from "../../src/lib/displays.js";

describe("roomOnPage", () => {
  const rows = 20;
  const cols = 12;

  it("starts at row 0 on an empty page", () => {
    expect(roomOnPage([], { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 0, y: 0, w: 4, h: 3 });
  });

  it("takes the first free spot from the top, to the right of an item if it is there", () => {
    const items = [{ x: 0, y: 0, w: 8, h: 4 }];
    expect(roomOnPage(items, { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 8, y: 0, w: 4, h: 3 });
  });

  // Bug: a free gap above the lowest item was ignored, so the widget went to a new page.
  it("uses a free gap above the lowest item when the bottom has no room", () => {
    const items = [{ x: 0, y: 0, w: 12, h: 3 }, { x: 0, y: 10, w: 12, h: 8 }];
    expect(roomOnPage(items, { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 0, y: 3, w: 4, h: 3 });
  });

  it("finds the gap beside an item, not only a full-width gap", () => {
    const items = [{ x: 0, y: 0, w: 8, h: 4 }, { x: 8, y: 0, w: 4, h: 2 }];
    expect(roomOnPage(items, { w: 4, h: 2 }, { rows, cols })).toEqual({ x: 8, y: 2, w: 4, h: 2 });
  });

  it("accepts a block whose bottom is exactly on the last visible row", () => {
    const items = [{ x: 0, y: 0, w: 12, h: 17 }];
    expect(roomOnPage(items, { w: 4, h: 3 }, { rows, cols })).toEqual({ x: 0, y: 17, w: 4, h: 3 });
  });

  it("returns null when the block would end below the visible rows", () => {
    const items = [{ x: 0, y: 0, w: 12, h: 18 }];
    expect(roomOnPage(items, { w: 4, h: 3 }, { rows, cols })).toBeNull();
  });

  it("returns null when no gap and no space below fits the block", () => {
    const items = [{ x: 0, y: 0, w: 12, h: 10 }, { x: 0, y: 10, w: 12, h: 8 }];
    expect(roomOnPage(items, { w: 4, h: 3 }, { rows, cols })).toBeNull();
  });

  it("returns null when the block is wider than the columns (a phone has one)", () => {
    expect(roomOnPage([], { w: 4, h: 3 }, { rows, cols: 1 })).toBeNull();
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
