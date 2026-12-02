import { inRemoveZone, pointerY, REMOVE_ZONE_HEIGHT } from "../src/layouts.js";
import { describe, expect, it } from "vitest";
import { cleanStored, placeDisplays, sizeOf, stackedLayout, toStored } from "../src/layouts.js";

const metric = (id, style = "bar") => ({ id, kind: "metric", source: "cpu", style, options: {} });

describe("placeDisplays", () => {
  it("keeps a stored position", () => {
    const placed = placeDisplays([metric("a")], [{ id: "a", x: 2, y: 1, w: 4, h: 3 }], 12);
    expect(placed).toEqual([{ id: "a", x: 2, y: 1, w: 4, h: 3 }]);
  });

  it("narrows a position that does not fit the screen", () => {
    const placed = placeDisplays([metric("a")], [{ id: "a", x: 6, y: 0, w: 6, h: 3 }], 8);
    expect(placed[0]).toMatchObject({ x: 2, w: 6 });
  });

  it("places a new display in the first free spot", () => {
    const placed = placeDisplays([metric("a"), metric("b")], [{ id: "a", x: 0, y: 0, w: 4, h: 3 }], 12);
    expect(placed.find((item) => item.id === "b")).toMatchObject({ x: 4, y: 0 });
  });

  it("never overlaps two displays", () => {
    const placed = placeDisplays([metric("a"), metric("b"), metric("c")], [], 12);
    for (let i = 0; i < placed.length; i += 1) {
      for (let j = i + 1; j < placed.length; j += 1) {
        const a = placed[i];
        const b = placed[j];
        const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
        expect(apart).toBe(true);
      }
    }
  });
});

describe("stackedLayout", () => {
  it("puts every display full width, one under the other, in order", () => {
    const stacked = stackedLayout([metric("a"), metric("b", "graph")]);
    expect(stacked.map((item) => item.id)).toEqual(["a", "b"]);
    expect(stacked.every((item) => item.x === 0 && item.w === 1)).toBe(true);
    expect(stacked[1].y).toBe(stacked[0].h);
  });
});

describe("sizes of the hardware displays", () => {
  it("sizes the processor and the graphics card as small cards", () => {
    // A new card is as tall as its lines: all the processor's four lines make one row more.
    expect(sizeOf({ kind: "processor", options: {} })).toEqual({ w: 4, h: 4 });
    expect(sizeOf({ kind: "graphics", options: {} })).toEqual({ w: 4, h: 5 });
  });

  it("sizes the network as a wide, short card", () => {
    expect(sizeOf({ kind: "network", options: {} })).toEqual({ w: 6, h: 3 });
  });

  it("sizes the memory and the drive as small cards", () => {
    expect(sizeOf({ kind: "memory", options: {} })).toEqual({ w: 4, h: 4 });
    expect(sizeOf({ kind: "drive", options: {} })).toEqual({ w: 4, h: 3 });
  });

  it("gives audio a wide card and the processes a taller one", () => {
    expect(sizeOf({ kind: "audio", options: {} })).toEqual({ w: 6, h: 3 });
    expect(sizeOf({ kind: "processes", options: {} })).toEqual({ w: 4, h: 4 });
  });
});

describe("sizes and storage", () => {
  it("gives a graph more room than a bar", () => {
    expect(sizeOf(metric("a", "graph")).h).toBeGreaterThan(sizeOf(metric("b", "bar")).h);
  });

  it("saves only the identifier and the rectangle", () => {
    expect(toStored([{ id: "a", x: 0, y: 0, w: 4, h: 3, moved: true }])).toEqual([
      { id: "a", x: 0, y: 0, w: 4, h: 3 },
    ]);
  });

  it("drops positions of displays that no longer exist", () => {
    const cleaned = cleanStored(
      [{ id: "gone", x: 0, y: 0, w: 4, h: 3 }, { id: "a", x: 10, y: 0, w: 4, h: 3 }],
      new Set(["a"]),
      8,
    );
    expect(cleaned).toEqual([{ id: "a", x: 4, y: 0, w: 4, h: 3 }]);
  });
});

describe("the removal zone", () => {
  it("takes a pointer above its bottom edge, and not one below", () => {
    expect(inRemoveZone(10)).toBe(true);
    expect(inRemoveZone(REMOVE_ZONE_HEIGHT)).toBe(true);
    expect(inRemoveZone(REMOVE_ZONE_HEIGHT + 1)).toBe(false);
    expect(inRemoveZone(undefined)).toBe(false);
  });

  it("reads the height of a mouse or a touch event", () => {
    expect(pointerY({ clientY: 42 })).toBe(42);
    expect(pointerY({ touches: [{ clientY: 7 }] })).toBe(7);
    expect(pointerY({ changedTouches: [{ clientY: 9 }] })).toBe(9);
    expect(pointerY(null)).toBeUndefined();
  });
});
