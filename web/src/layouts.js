// Grid positions of the displays, for each screen width. Pure functions.
//
// Three layouts: "desktop" (12 columns) and "tablet" (8 columns) are stored in the
// configuration, where the user moves and resizes them. "phone" (one column) is never
// stored: the displays are stacked in their order, which needs no gesture on a small
// screen and so cannot be moved by accident.

import { requiredSize } from "./displaySize.js";

export const COLUMNS = { desktop: 12, tablet: 8, phone: 1 };
// The widest screen (in pixels) that each layout is used for. Above the desktop width
// the desktop layout is used too.
export const BREAKPOINTS = { desktop: 900, tablet: 600, phone: 0 };
export const ROW_HEIGHT = 40; // pixels per grid row

// The default size of a display, in grid cells. The hardware cards take their height from what
// they show (requiredSize), so a new card already has the right height; the other kinds keep the
// sizes they always had.
export function defaultSize(display) {
  const computed = requiredSize(display);
  if (computed) return computed;
  if (display.kind === "forecast") return { w: 8, h: 4 };
  if (display.kind === "feed") return { w: 6, h: 5 };
  if (display.style === "graph") return { w: 6, h: 5 };
  if (display.style === "disk") return { w: 4, h: 4 };
  return { w: 4, h: 3 };
}

// The former name of defaultSize, kept for the callers that still use it.
export const sizeOf = defaultSize;

function overlaps(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

// The first free place, scanning rows from the top, for a block of w by h cells.
export function firstFreeSpot(occupied, w, columns) {
  for (let y = 0; y < 1000; y += 1) {
    for (let x = 0; x + w <= columns; x += 1) {
      const candidate = { x, y, w, h: 1 };
      if (!occupied.some((item) => overlaps(item, candidate))) return { x, y };
    }
  }
  return { x: 0, y: 0 };
}

// The positions of the displays on a layout with `columns` columns. A display that
// has a stored position keeps it (narrowed if the screen is narrower); a display
// without one is placed in the first free spot.
export function placeDisplays(displays, stored, columns) {
  const known = new Map((stored || []).map((item) => [item.id, item]));
  const placed = [];
  // Displays with a stored position first, so that new ones fill the gaps around them.
  const withPosition = displays.filter((display) => known.has(display.id));
  const without = displays.filter((display) => !known.has(display.id));
  for (const display of withPosition) {
    const item = known.get(display.id);
    const w = Math.min(item.w, columns);
    const x = Math.min(item.x, columns - w);
    placed.push({ id: display.id, x, y: item.y, w, h: item.h });
  }
  for (const display of without) {
    const size = defaultSize(display);
    const w = Math.min(size.w, columns);
    const spot = firstFreeSpot(placed, w, columns);
    placed.push({ id: display.id, x: spot.x, y: spot.y, w, h: size.h });
  }
  return placed;
}

// The phone layout: every display full width, in the order of the list.
export function stackedLayout(displays) {
  let y = 0;
  return displays.map((display) => {
    const { h } = defaultSize(display);
    const item = { id: display.id, x: 0, y, w: 1, h };
    y += h;
    return item;
  });
}

// What is saved: only the id and the rectangle of each display.
export function toStored(items) {
  return items.map(({ id, x, y, w, h }) => ({ id, x, y, w, h }));
}

// Keeps only the positions of displays that still exist, and each inside its grid.
export function cleanStored(stored, displayIds, columns) {
  return (stored || [])
    .filter((item) => displayIds.has(item.id))
    .map((item) => {
      const w = Math.min(Math.max(1, item.w), columns);
      return { id: item.id, x: Math.min(item.x, columns - w), y: item.y, w, h: item.h };
    });
}

// The height, in pixels, of the removal zone at the top of the screen while a display is
// dragged: a display released with its pointer inside it is removed (after confirmation).
export const REMOVE_ZONE_HEIGHT = 84;

// Whether a pointer at height `y` (from the top of the screen) is inside the removal zone.
export function inRemoveZone(y, height = REMOVE_ZONE_HEIGHT) {
  return typeof y === "number" && y <= height;
}

// The vertical position of a drag event: a mouse event has clientY, a touch has it on its
// first touch point.
export function pointerY(event) {
  if (!event) return undefined;
  if (typeof event.clientY === "number") return event.clientY;
  const touch = event.touches?.[0] ?? event.changedTouches?.[0];
  return touch?.clientY;
}

// The horizontal position of a drag event: a mouse event has clientX, a touch has it on its
// first touch point.
export function pointerX(event) {
  if (!event) return undefined;
  if (typeof event.clientX === "number") return event.clientX;
  const touch = event.touches?.[0] ?? event.changedTouches?.[0];
  return touch?.clientX;
}

// Whether a pointer at horizontal position `x` is beyond the right edge of the visible area
// (`right`): a display released there moves to a new page.
export function isBeyondRight(x, right) {
  return typeof x === "number" && typeof right === "number" && x > right;
}

// Which edge of the grid a pointer at horizontal position `x` is over: -1 within `width` pixels of
// the left edge, 1 within `width` of the right one, 0 elsewhere. It turns the page while a display
// is carried there.
export function edgeDirection(x, left, right, width) {
  if (typeof x !== "number") return 0;
  if (x < left + width) return -1;
  if (x > right - width) return 1;
  return 0;
}

// The grid cell under a point, given in pixels from the grid's top-left corner. The columns are as
// wide as react-grid-layout draws them: the grid's width less the margins between columns, shared
// by the columns. Rows are `rowStep` pixels apart (row height plus margin).
export function cellAt(x, y, { gridWidth, columns, margin, rowStep }) {
  const colWidth = (gridWidth - margin * (columns - 1)) / columns;
  const step = colWidth + margin;
  return {
    x: Math.max(0, Math.round(x / step)),
    y: Math.max(0, Math.round(y / rowStep)),
  };
}

// The stored positions with one display moved to the given place: its old entry is replaced, the
// others are kept as they are. Used to draw a display the pointer carries.
export function withPlacement(stored, placement) {
  const others = (stored || []).filter((item) => item.id !== placement.id);
  return [...others, { id: placement.id, x: placement.x, y: placement.y, w: placement.w, h: placement.h }];
}
