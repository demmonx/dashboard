// The pages of the dashboard seen as a carousel: which page is shown, and whether a
// gesture is a swipe. Pure functions, so the rules are tested without a screen.

// A swipe must travel this far, in pixels, to turn the page: a shorter move is a tap or
// a tremor of the finger, not a request to change page.
export const SWIPE_MIN_DISTANCE = 50;

// The page index kept inside the pages that exist. The index is kept in state, so it has
// to be clamped again when a page is removed.
export function clampPage(index, count) {
  if (!Number.isInteger(index) || index < 0) return 0;
  return Math.min(index, Math.max(0, count - 1));
}

// The direction of a swipe from the distance moved since the touch started: -1 for a
// swipe to the left (the next page), 1 for a swipe to the right (the previous page), or 0
// for none. A movement more vertical than horizontal is a scroll, not a swipe.
// A swipe that started while a display was being dragged is never a page change.
export function swipeDirection(dx, dy, { dragging = false } = {}) {
  if (dragging) return 0;
  if (Math.abs(dx) < SWIPE_MIN_DISTANCE) return 0;
  if (Math.abs(dy) > Math.abs(dx)) return 0;
  return dx < 0 ? -1 : 1;
}
