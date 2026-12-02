// Room on a page of the dashboard: where a new widget can go without being placed over
// the others, and how many grid rows the window shows. Pure functions, so the rules are
// tested without a screen.

// The gap, in pixels, between two grid rows (the grid's margin). A block of h rows is
// h * rowHeight + (h - 1) * GRID_MARGIN pixels tall, so the pitch of one row is their sum.
export const GRID_MARGIN = 12;

// The lowest row used by the items: where the next free row starts. An empty page starts
// at row 0.
export function bottomOf(items) {
  let bottom = 0;
  for (const item of items) {
    bottom = Math.max(bottom, item.y + item.h);
  }
  return bottom;
}

// A place for a block of `size` (w by h) below every item, at the left edge of the page, if
// it fits in `cols` columns and ends within `rows` rows. Otherwise null: the page has no room.
// The block goes below the lowest item rather than into a gap, so it never overlaps.
export function roomAtEnd(items, size, { rows, cols }) {
  if (size.w > cols) return null;
  const y = bottomOf(items);
  if (y + size.h > rows) return null;
  return { x: 0, y, w: size.w, h: size.h };
}

// How many whole grid rows fit between the top of the grid (`topOffset` pixels from the top
// of the window) and the bottom of the window. A row only counts when it is entirely visible:
// the last row of n rows ends n * rowPitch - GRID_MARGIN pixels from the top, so the margin
// is added back before dividing. Never negative.
export function visibleRows(windowHeight, topOffset, rowPitch) {
  const available = windowHeight - topOffset + GRID_MARGIN;
  if (!Number.isFinite(available) || !(rowPitch > 0)) return 0;
  return Math.max(0, Math.floor(available / rowPitch));
}
