// The height of a hardware display's card, computed from what the card shows. The grid rows
// have a fixed height, so a card with more lines needs more rows: this module counts the lines
// and the usage style and says how many rows the card needs. Pure functions, tested in
// tests/displaySize.test.js.

import { FLAG_OPTIONS, USAGE_KINDS, clampCount, usageStyleOf } from "./displays.js";

// The default width, in grid columns, of each kind whose height is computed here. The width is
// never changed by an edit: only the height follows the content.
const WIDTHS = {
  processor: 4,
  graphics: 4,
  memory: 4,
  drive: 4,
  network: 6,
  audio: 6,
  processes: 4,
};

// The header and the first two lines fit in the base height. Each line beyond them adds half a
// row; the halves are added up for the whole card and rounded up, so two extra lines make one row.
export const BASE_HEIGHT = 3;
export const LINES_IN_BASE = 2;

// A half gauge or a graph is drawn one row taller than the bar.
const TALL_STYLES = ["gauge", "graph"];

// The processes card: one header row, then one row per four processes (rounded up).
const PROCESSES_HEADER_ROWS = 2;
export const PROCESSES_PER_ROW = 4;

// Whether the height of a kind is computed by this module (the others keep their sizes).
export function isSizedKind(kind) {
  return Object.prototype.hasOwnProperty.call(WIDTHS, kind);
}

// An option counts as on unless it is off: an option that was never saved is on, as in the form.
function isOn(options, key) {
  return Boolean(options[key] ?? true);
}

// The size, in grid cells, that a display's card needs: its default width and the height its
// lines and usage style call for. Returns null for the kinds whose size is not computed here.
export function requiredSize(display) {
  if (!display || !isSizedKind(display.kind)) return null;
  const options = display.options || {};
  const w = WIDTHS[display.kind];

  if (display.kind === "processes") {
    const rows = Math.ceil(clampCount(options.count) / PROCESSES_PER_ROW);
    return { w, h: PROCESSES_HEADER_ROWS + rows };
  }

  // Each enabled option of the kind is one text line of the card (the usage line included,
  // since show_usage is one of the options).
  const lines = (FLAG_OPTIONS[display.kind] || []).filter((key) => isOn(options, key)).length;
  let h = BASE_HEIGHT + Math.ceil(Math.max(0, lines - LINES_IN_BASE) / 2);

  // The usage style only shows when the usage is on: a hidden gauge takes no room.
  const showsUsage = USAGE_KINDS.includes(display.kind) && isOn(options, "show_usage");
  if (showsUsage && TALL_STYLES.includes(usageStyleOf(options.usage_style))) h += 1;

  return { w, h };
}
