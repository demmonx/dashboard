// Changes to the browser's part of the configuration (the "web" section): feeds,
// places, displays and layouts. Each function returns a new section and never changes
// its argument. The server checks everything again (web_settings.py), these checks
// only give the user an immediate message.

import { uniqueId } from "./displays.js";
import { requiredSize } from "./displaySize.js";

// The refresh rate of the figures, in seconds: the server accepts a whole number from 1 to 60.
export const REFRESH_MIN = 1;
export const REFRESH_MAX = 60;
export const DEFAULT_REFRESH_SECONDS = 2;

// The number of dashboard pages: the server accepts a whole number from 1 to 5.
export const PAGES_MIN = 1;
export const PAGES_MAX = 5;

export function emptyWeb() {
  return {
    feeds: [],
    places: [],
    displays: [],
    layouts: {},
    refresh_seconds: DEFAULT_REFRESH_SECONDS,
    pages: PAGES_MIN,
  };
}

// The number of pages of a web section. A missing or unusable value gives one page, so the
// dashboard always has a page to show.
export function pageCountOf(web) {
  const value = web ? web.pages : undefined;
  return Number.isInteger(value) && value >= PAGES_MIN && value <= PAGES_MAX ? value : PAGES_MIN;
}

// The page a display is on (0 is the first page). A display without a page is on page 0.
export function displayPageOf(display) {
  const value = display ? display.page : undefined;
  return Number.isInteger(value) && value >= 0 ? value : 0;
}

// The displays of one page, in their order in the document.
export function displaysOnPage(web, page) {
  return web.displays.filter((display) => displayPageOf(display) === page);
}

// Moves a display to another page. The page must exist (0 to pages - 1).
export function setDisplayPage(web, id, page) {
  const count = pageCountOf(web);
  if (!Number.isInteger(page) || page < 0 || page >= count) {
    return { error: `The page must be from 1 to ${count}.` };
  }
  const displays = web.displays.map((display) => (display.id === id ? { ...display, page } : display));
  return { web: { ...web, displays } };
}

// Merges new options into a display (its kind, identifier and page are kept) and sets its height
// in every saved layout to what its content now needs. The width and the position are kept, and
// the other displays are left as they are. A kind whose height is not computed keeps its layout.
export function applyDisplayOptions(web, id, options) {
  const target = web.displays.find((display) => display.id === id);
  if (!target) return { error: "This display no longer exists." };
  const display = { ...target, options: { ...target.options, ...options } };
  const size = requiredSize(display);
  const displays = web.displays.map((item) => (item.id === id ? display : item));
  const layouts = {};
  for (const [name, items] of Object.entries(web.layouts)) {
    layouts[name] = items.map((item) => (item.id === id && size ? { ...item, h: size.h } : item));
  }
  return { web: { ...web, displays, layouts } };
}

// Adds an empty page at the end, up to the maximum number of pages.
export function addPage(web) {
  const count = pageCountOf(web);
  if (count >= PAGES_MAX) return { error: `A dashboard has at most ${PAGES_MAX} pages.` };
  return { web: { ...web, pages: count + 1 } };
}

// Removes the last page. Only the last page can go, so the other pages keep their numbers.
// A page that still holds a display, or the only page, is refused with a message.
export function removePage(web, index) {
  const count = pageCountOf(web);
  if (count <= PAGES_MIN) return { error: "The dashboard needs at least one page." };
  if (index !== count - 1) return { error: "Only the last page can be removed." };
  if (displaysOnPage(web, index).length > 0) {
    return { error: "Move the displays of this page to another page first." };
  }
  return { web: { ...web, pages: count - 1 } };
}

// The refresh rate of a web section. A missing or unusable value gives the default, so the
// page always polls at a rate the server accepts.
export function refreshOf(web) {
  const value = web ? web.refresh_seconds : undefined;
  return Number.isInteger(value) && value >= REFRESH_MIN && value <= REFRESH_MAX
    ? value
    : DEFAULT_REFRESH_SECONDS;
}

// Sets the refresh rate from what the user typed (text or number). Only plain digits
// from 1 to 60 are accepted: "2.5", "1e1" or "-3" are refused, with a message.
export function setRefreshSeconds(web, typed) {
  const text = String(typed ?? "").trim();
  if (!/^\d+$/.test(text) || Number(text) < REFRESH_MIN || Number(text) > REFRESH_MAX) {
    return { error: `The refresh must be a whole number of seconds from ${REFRESH_MIN} to ${REFRESH_MAX}.` };
  }
  return { web: { ...web, refresh_seconds: Number(text) } };
}

// The section of a configuration document, filled in when the file has none yet.
export function webOf(document) {
  return { ...emptyWeb(), ...(document && document.web ? document.web : {}) };
}

export function withWeb(document, web) {
  return { ...document, web };
}

function isWebAddress(text) {
  return /^https?:\/\/\S+$/i.test(text);
}

// The name of a feed or a place, as the user typed it, or an error message.
function cleanName(name, what, taken) {
  const text = (name || "").trim();
  if (!text) return { error: `The ${what} needs a name.` };
  if (text.length > 60) return { error: `The ${what} name is longer than 60 characters.` };
  if (taken.includes(text)) return { error: `A ${what} is already called "${text}".` };
  return { value: text };
}

export function addFeed(web, { name, url }) {
  const named = cleanName(name, "feed", web.feeds.map((feed) => feed.name));
  if (named.error) return { error: named.error };
  if (!isWebAddress((url || "").trim())) {
    return { error: "A feed address must start with http:// or https://." };
  }
  const feed = { name: named.value, url: url.trim() };
  return { web: { ...web, feeds: [...web.feeds, feed] } };
}

// Removes a feed and the displays that show it (they would be refused otherwise).
export function removeFeed(web, name) {
  return {
    ...web,
    feeds: web.feeds.filter((feed) => feed.name !== name),
    displays: web.displays.filter((display) => !(display.kind === "feed" && display.options.feed === name)),
  };
}

// A place is a city name, or a pair of coordinates typed with a point or a comma.
// A place is found by its city name: the form no longer takes coordinates. Places saved
// with coordinates before still work (the server accepts them).
export function addPlace(web, { name, city }) {
  const named = cleanName(name, "place", web.places.map((place) => place.name));
  if (named.error) return { error: named.error };
  if (!city || !city.trim()) return { error: "Give a city name." };
  return { web: { ...web, places: [...web.places, { name: named.value, city: city.trim() }] } };
}

// Removes a place and the displays that use it.
export function removePlace(web, name) {
  return {
    ...web,
    places: web.places.filter((place) => place.name !== name),
    displays: web.displays.filter((display) => !(display.options && display.options.place === name)),
  };
}

// Adds a display with an identifier no other display has, and no stored position yet.
// It goes on the first page unless another page is given.
export function addDisplay(web, display, page = 0) {
  const ids = new Set(web.displays.map((item) => item.id));
  const withId = { ...display, id: uniqueId(display, ids), page };
  return { ...web, displays: [...web.displays, withId] };
}

// Removes a display and its positions on every layout.
export function removeDisplay(web, id) {
  const layouts = {};
  for (const [name, items] of Object.entries(web.layouts)) {
    layouts[name] = items.filter((item) => item.id !== id);
  }
  return { ...web, displays: web.displays.filter((display) => display.id !== id), layouts };
}

export function setLayout(web, name, items) {
  return { ...web, layouts: { ...web.layouts, [name]: items } };
}

// Saves the positions of some displays (the ones of the page being edited) and keeps the
// positions of the others: each page is laid out on its own, but they share one layout list.
export function setPageLayout(web, name, items) {
  const edited = new Set(items.map((item) => item.id));
  const kept = (web.layouts[name] || []).filter((item) => !edited.has(item.id));
  return { ...web, layouts: { ...web.layouts, [name]: [...kept, ...items] } };
}

// Replaces the feeds and the places, and drops what depends on a feed or a place that is
// gone: the displays that show it, and their positions. The server would refuse a section
// that names a missing feed or place, so nothing is left dangling.
export function replaceFeedsAndPlaces(web, feeds, places) {
  const feedNames = new Set(feeds.map((feed) => feed.name));
  const placeNames = new Set(places.map((place) => place.name));
  const displays = web.displays.filter((display) => {
    if (display.kind === "feed") return feedNames.has(display.options.feed);
    if (display.kind === "weather" || display.kind === "forecast") {
      return placeNames.has(display.options.place);
    }
    return true;
  });
  const kept = new Set(displays.map((display) => display.id));
  const layouts = {};
  for (const [name, items] of Object.entries(web.layouts)) {
    layouts[name] = items.filter((item) => kept.has(item.id));
  }
  return { ...web, feeds, places, displays, layouts };
}

// Removes every page that holds no display, and keeps the others in their order: the displays
// move to the new numbers, and the dashboard keeps at least one page. Refused when there is no
// empty page to remove.
export function removeEmptyPages(web) {
  const count = pageCountOf(web);
  const used = [];
  for (let page = 0; page < count; page += 1) {
    if (displaysOnPage(web, page).length > 0) used.push(page);
  }
  if (count <= 1 || used.length === count) return { error: "There is no empty page to remove." };
  const keep = used.length === 0 ? [0] : used;
  const renumber = new Map(keep.map((old, index) => [old, index]));
  const displays = web.displays.map((display) => ({
    ...display,
    page: renumber.get(displayPageOf(display)) ?? 0,
  }));
  return { web: { ...web, pages: keep.length, displays } };
}

// Forgets the saved position of a display in every layout: it is then placed by the grid in
// free room, as a display that has never been placed (used when it moves to another page).
export function forgetPosition(web, id) {
  const layouts = {};
  for (const [name, items] of Object.entries(web.layouts)) {
    layouts[name] = items.filter((item) => item.id !== id);
  }
  return { ...web, layouts };
}

// Drops the last page while it holds no display (the dashboard keeps at least one page). Used
// after a display is removed, so that an emptied last page does not stay behind.
export function trimEmptyLastPage(web) {
  let count = pageCountOf(web);
  while (count > 1 && displaysOnPage(web, count - 1).length === 0) count -= 1;
  return count === pageCountOf(web) ? web : { ...web, pages: count };
}
