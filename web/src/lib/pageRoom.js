// Room on a page of the dashboard: where a new widget can go without being placed over
// the others, and how many grid rows the window shows. Pure functions, so the rules are
// tested without a screen.

// The gap, in pixels, between two grid rows (the grid's margin). A block of h rows is
// h * rowHeight + (h - 1) * GRID_MARGIN pixels tall, so the pitch of one row is their sum.
export const GRID_MARGIN = 12;

// A place for a block of `size` (w by h) on the page, in the first free spot scanning rows
// from the top and columns from the left, so that it fits in `cols` columns and ends within
// `rows` rows. Otherwise null: the page has no room. A gap above the lowest item counts as
// room too (a widget removed from the middle of a page leaves one). The block never overlaps.
export function roomOnPage(items, size, { rows, cols }) {
  if (size.w > cols) return null;
  for (let y = 0; y + size.h <= rows; y += 1) {
    for (let x = 0; x + size.w <= cols; x += 1) {
      const block = { x, y, w: size.w, h: size.h };
      if (!items.some((item) => overlaps(item, block))) return block;
    }
  }
  return null;
}

// Two rectangles of grid cells share a cell.
function overlaps(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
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
