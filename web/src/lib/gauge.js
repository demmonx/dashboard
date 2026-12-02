// Geometry and values of the half-circle gauge, kept apart from the component so that
// they can be tested without a DOM.

import { clamp } from "./format.js";

// The gauge is drawn in a 200 by 110 box: the top half of a circle of radius 85 centred
// on (100, 100). The bottom strip leaves room for the figure under the arc's ends.
export const GAUGE_VIEW_BOX = "0 0 200 110";

// The arc runs from the left end to the right end over the top of the circle.
export const ARC_PATH = "M 15 100 A 85 85 0 0 1 185 100";

// The paths use pathLength = 100, so the filled part is a dash offset in percent of the
// arc. This avoids computing arc endpoints for every value.
export const ARC_LENGTH = 100;

// A percentage kept in 0..100, or null when the dashboard has no figure. Values outside
// the range are clamped so that the arc never overflows its track.
export function gaugeValue(value) {
  if (value == null || Number.isNaN(value)) return null;
  return clamp(value, 0, 100);
}

// The dash offset that leaves the filled part of the arc for a value. A missing value
// leaves the arc empty, the same as the other styles show a dash for no figure.
export function fillOffset(value) {
  const shown = gaugeValue(value);
  return shown == null ? ARC_LENGTH : ARC_LENGTH - shown;
}
