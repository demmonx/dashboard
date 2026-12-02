// The logic of the browser editor of the USB screen's pages. It works on the whole
// configuration document (the one GET /settings returns) and on the description the
// server gives at GET /usb/catalog (usb_catalog.describe()). Every function returns a
// new document, or an error message, and never changes its arguments: the component
// keeps the previous document until the user's change is accepted.
//
// The rules are those of usb_dashboard/config.py, hotkeys.py, layout.py and of the
// former tkinter layout editor, which this file reproduces so that the
// browser behaves the same. The server checks the document again when it is saved, so
// these checks only give the user an immediate, readable message; a document that passes
// here is still checked by the server.

// The ways a widget identifier may be written: lowercase, starting with a letter.
// The pattern itself comes from the catalog, so the two sides cannot drift apart.
export function idRegExp(catalog) {
  // The catalog's pattern already ends with "$"; it is anchored here at both ends.
  return new RegExp(`^${catalog.id_pattern.replace(/\$$/, "")}$`);
}

export function screenOf(catalog) {
  return { width: catalog.screen.width, height: catalog.screen.height };
}

export function pagesOf(document) {
  return document && Array.isArray(document.pages) ? document.pages : [];
}

function withPages(document, pages) {
  return { ...document, pages };
}

// Returns the widget kind of the catalog with this name, or undefined.
export function kindOf(catalog, name) {
  return catalog.widgets.find((kind) => kind.name === name);
}

// The rectangle a widget takes on the screen: its position and its kind's fixed size.
// Null when the kind is unknown, so that the caller can report it.
export function boxOf(widget, catalog) {
  const kind = kindOf(catalog, widget.type);
  if (!kind) return null;
  return { x: widget.x, y: widget.y, width: kind.width, height: kind.height };
}

// Two rectangles share at least one pixel. Touching edges do not count (side by side is
// allowed), exactly as layout.Box.intersects.
export function intersects(a, b) {
  return a.x < b.x + b.width && b.x < a.x + a.width
    && a.y < b.y + b.height && b.y < a.y + a.height;
}

function insideScreen(box, screen) {
  return box.x >= 0 && box.y >= 0 && box.x + box.width <= screen.width
    && box.y + box.height <= screen.height;
}

// The option values a new widget of a kind starts with: the catalog's defaults.
export function defaultOptions(catalog, typeName) {
  const kind = kindOf(catalog, typeName);
  if (!kind) return {};
  return Object.fromEntries(kind.options.map((option) => [option.name, option.default]));
}

// Whether a time zone name is one the system knows (what ZoneInfo checks in Python).
function isTimeZone(name) {
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: name });
    return true;
  } catch {
    return false;
  }
}

// A whole number as text, the way the file keeps it: optional sign, digits, no more.
function wholeNumber(text) {
  const trimmed = String(text).trim();
  return /^[+-]?\d+$/.test(trimmed) ? Number(trimmed) : null;
}

// The message for one option value that cannot work, or null when the value is fine.
// The rules come from the catalog entry of the option (its kind, choices and range).
export function optionError(option, value) {
  if (option.kind === "bool") {
    return typeof value === "boolean" ? null : "expected yes or no";
  }
  const text = value === undefined || value === null ? "" : String(value);
  if (option.kind === "timezone") {
    return isTimeZone(text.trim()) ? null : `unknown time zone: "${text}"`;
  }
  if (option.kind === "choice") {
    return option.choices.includes(text) ? null : `"${text}" is not one of ${option.choices.join(", ")}`;
  }
  if (option.kind === "int") {
    const number = wholeNumber(text);
    if (number === null) return `"${text}" is not a whole number`;
    if (number < option.minimum || number > option.maximum) {
      return `${number} is not between ${option.minimum} and ${option.maximum}`;
    }
    return null;
  }
  return null; // free text: any value is accepted
}

// The messages for the rules that concern a kind of widget as a whole (the city and the
// coordinates of a weather widget, the address of a feed, the drive letter of a disk).
// They mirror config.py's _check_options; an unknown kind is reported by the caller.
function kindErrors(widget) {
  const options = widget.options || {};
  const text = (name) => String(options[name] ?? "").trim();
  const errors = [];
  if (widget.type === "weather" || widget.type === "forecast") {
    if (!text("city")) errors.push("the city is empty");
    const latitude = text("latitude");
    const longitude = text("longitude");
    if (Boolean(latitude) !== Boolean(longitude)) {
      errors.push("latitude and longitude go together");
    } else if (latitude) {
      // A decimal comma is accepted, as typed on a French keyboard.
      const lat = Number(latitude.replace(",", "."));
      const lon = Number(longitude.replace(",", "."));
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
        errors.push("invalid latitude or longitude");
      } else if (Math.abs(lat) > 90 || Math.abs(lon) > 180) {
        errors.push("latitude or longitude out of range");
      }
    }
  }
  if (widget.type === "rss" && !/^https?:\/\/\S+$/i.test(text("url"))) {
    errors.push("the feed address must start with http:// or https://");
  }
  if (widget.type === "disk" && !/^[A-Za-z]:?\\?$/.test(text("drive"))) {
    errors.push(`invalid drive "${text("drive")}" (for example C:)`);
  }
  return errors;
}

// Every error of one widget (identifier, kind, options and the kind's own rules), as
// messages that name the widget. An empty list means the widget is valid.
export function widgetErrors(widget, catalog) {
  const kind = kindOf(catalog, widget.type);
  if (!kind) return [`widget "${widget.id}": unknown type "${widget.type}"`];
  const errors = [];
  if (!idRegExp(catalog).test(widget.id)) {
    errors.push(`invalid identifier "${widget.id}" (lowercase letters, digits and _, starting with a letter)`);
  }
  for (const option of kind.options) {
    const message = optionError(option, (widget.options || {})[option.name]);
    if (message) errors.push(`widget "${widget.id}", option "${option.label}": ${message}`);
  }
  for (const message of kindErrors(widget)) errors.push(`widget "${widget.id}": ${message}`);
  return errors;
}

// The errors of a page's layout: widgets outside the screen, and widgets that overlap.
// Pairs are reported once, as layout.overlaps does.
export function layoutErrors(widgets, catalog) {
  const screen = screenOf(catalog);
  const errors = [];
  const boxes = widgets.map((widget) => ({ id: widget.id, box: boxOf(widget, catalog) }));
  for (const { id, box } of boxes) {
    if (box && !insideScreen(box, screen)) errors.push(`layout: "${id}" is outside the screen`);
  }
  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i];
      const b = boxes[j];
      if (a.box && b.box && intersects(a.box, b.box)) {
        errors.push(`layout: widgets overlap: "${a.id}" and "${b.id}"`);
      }
    }
  }
  return errors;
}

// --- Shortcuts -------------------------------------------------------------
//
// Mirrors hotkeys.py: a shortcut is modifiers and one key joined by "+". The key names and
// the modifier names come from the catalog (usb_catalog.describe), so the two sides cannot
// disagree. The canonical spelling puts the modifiers in this fixed order, as hotkeys.normalize.
const MODIFIER_ORDER = ["alt", "ctrl", "shift", "win"];
// "control" is an alias of "ctrl" in the file.
const MODIFIER_ALIASES = { control: "ctrl" };

// The canonical spelling of a shortcut ("Ctrl+Alt+Right" becomes "alt+ctrl+right"), or an
// error message. Two shortcuts with the same canonical spelling are the same key press.
export function normalizeHotkey(text, catalog) {
  const source = String(text ?? "");
  const parts = source.split("+").map((part) => part.trim().toLowerCase());
  if (!source.trim() || parts.includes("")) {
    return { error: `invalid shortcut "${source}": expected something like ctrl+alt+right` };
  }
  const key = parts[parts.length - 1];
  const modifiers = new Set();
  for (const name of parts.slice(0, -1)) {
    if (!(catalog.modifiers || []).includes(name)) {
      return { error: `invalid shortcut "${source}": unknown modifier "${name}" (use alt, ctrl, shift, win)` };
    }
    modifiers.add(MODIFIER_ALIASES[name] ?? name);
  }
  // A bare key would steal that key from every program, so a modifier is required.
  if (modifiers.size === 0) return { error: `invalid shortcut "${source}": add a modifier such as ctrl or alt` };
  if (!(catalog.keys || []).includes(key)) return { error: `invalid shortcut "${source}": unknown key "${key}"` };
  return { canonical: [...MODIFIER_ORDER.filter((name) => modifiers.has(name)), key].join("+") };
}

// The message for one shortcut that cannot work, or null for an empty field (no shortcut,
// which is valid) and for a valid one.
export function hotkeyError(text, catalog) {
  if (!String(text ?? "").trim()) return null;
  return normalizeHotkey(text, catalog).error ?? null;
}

// Every shortcut problem of the document: invalid ones, and two shortcuts for the same key
// press. Each message names what the shortcut is for: the action's label or the page.
export function hotkeyErrors(document, catalog) {
  const shortcuts = [];
  for (const action of catalog.hotkeys || []) {
    shortcuts.push({ owner: `"${action.label}"`, text: (document.hotkeys || {})[action.action] });
  }
  for (const page of pagesOf(document)) {
    shortcuts.push({ owner: `page "${page.name}"`, text: page.hotkey });
  }
  const errors = [];
  const used = new Map(); // canonical shortcut -> the owner that uses it
  for (const { owner, text } of shortcuts) {
    if (!String(text ?? "").trim()) continue; // no shortcut: valid
    const result = normalizeHotkey(text, catalog);
    if (result.error) {
      errors.push(`${owner}: ${result.error}`);
    } else if (used.has(result.canonical)) {
      errors.push(`shortcut "${text}" is used for both ${used.get(result.canonical)} and ${owner}`);
    } else {
      used.set(result.canonical, owner);
    }
  }
  return errors;
}

// Sets the shortcut of a global action. Any text is accepted here, as the former tkinter editor does
// while the user types: the rules are checked by validateDocument before a save.
export function setHotkey(document, action, text) {
  return { document: { ...document, hotkeys: { ...(document.hotkeys || {}), [action]: text } } };
}

// Sets the shortcut that jumps straight to one page.
export function setPageHotkey(document, pageIndex, text) {
  const pages = pagesOf(document);
  if (!pages[pageIndex]) return { error: "No such page." };
  return {
    document: withPages(document, pages.map((page, index) => (
      index === pageIndex ? { ...page, hotkey: text } : page
    ))),
  };
}

// --- Defaults --------------------------------------------------------------

// Replaces the pages and the shortcuts with the defaults of config.py, as the former tkinter
// editor's Defaults button does. The colours are not part of it: they belong to the
// Configuration view. The browser's own section (web) and the rest of the document are kept.
export function useDefaults(document, catalog) {
  const hotkeys = Object.fromEntries((catalog.hotkeys || []).map((entry) => [entry.action, entry.default]));
  const pages = JSON.parse(JSON.stringify(catalog.default_pages || []));
  return { document: { ...document, hotkeys, pages } };
}

// Every error of the document, page by page. An empty list means the document can be
// saved (the server still has the last word). Used before a save and to show the user
// what is wrong, next to the page or the widget concerned.
export function validateDocument(document, catalog) {
  const pages = pagesOf(document);
  const errors = [];
  if (pages.length === 0) errors.push("there must be at least one page");
  const names = new Set();
  for (const page of pages) {
    const name = String(page.name ?? "");
    if (!name.trim()) errors.push("a page has no name");
    if (names.has(name)) errors.push(`two pages are called "${name}"`);
    names.add(name);
    const ids = new Set();
    for (const widget of page.widgets || []) {
      if (ids.has(widget.id)) errors.push(`page "${name}": duplicate identifier "${widget.id}"`);
      ids.add(widget.id);
      for (const message of widgetErrors(widget, catalog)) errors.push(`page "${name}": ${message}`);
    }
    for (const message of layoutErrors(page.widgets || [], catalog)) {
      errors.push(`page "${name}": ${message}`);
    }
  }
  errors.push(...hotkeyErrors(document, catalog));
  return errors;
}

// The first page name not used yet: "Page 2" after "Main" when a page is added, as the
// former tkinter editor names them.
export function nextPageName(document) {
  const names = new Set(pagesOf(document).map((page) => page.name));
  let number = pagesOf(document).length + 1;
  while (names.has(`Page ${number}`)) number += 1;
  return `Page ${number}`;
}

// A page name as the user typed it, or an error when it cannot be used.
function checkPageName(document, index, name) {
  const text = String(name ?? "").trim();
  if (!text) return { error: "A page needs a name." };
  if (text.length > 60) return { error: "The page name is longer than 60 characters." };
  const clash = pagesOf(document).some((page, other) => other !== index && page.name === text);
  if (clash) return { error: `A page is already called "${text}".` };
  return { value: text };
}

// Adds an empty page at the end. The name must be free and not empty.
export function addPage(document, name = nextPageName(document)) {
  const checked = checkPageName(document, -1, name);
  if (checked.error) return { error: checked.error };
  const page = { name: checked.value, hotkey: "", widgets: [] };
  return { document: withPages(document, [...pagesOf(document), page]) };
}

export function renamePage(document, index, name) {
  const pages = pagesOf(document);
  if (!pages[index]) return { error: "No such page." };
  const checked = checkPageName(document, index, name);
  if (checked.error) return { error: checked.error };
  return {
    document: withPages(document, pages.map((page, other) => (
      other === index ? { ...page, name: checked.value } : page
    ))),
  };
}

// Removes a page; a dashboard always keeps at least one page (as the former tkinter editor).
export function removePage(document, index) {
  const pages = pagesOf(document);
  if (!pages[index]) return { error: "No such page." };
  if (pages.length === 1) return { error: "A dashboard needs at least one page." };
  return { document: withPages(document, pages.filter((_page, other) => other !== index)) };
}

// Moves a page one place up (delta -1) or down (delta 1). The order is the order of
// the next and previous page shortcuts, so it matters to the daemon.
export function movePage(document, index, delta) {
  const pages = pagesOf(document);
  const target = index + delta;
  if (!pages[index]) return { error: "No such page." };
  if (target < 0 || target >= pages.length) return { document };
  const moved = [...pages];
  [moved[index], moved[target]] = [moved[target], moved[index]];
  return { document: withPages(document, moved) };
}

// Moves the page at `from` so that it ends at the place `to` of the list. This is the drag
// and drop of the Pages list: the order is the order of the next and previous page shortcuts,
// as for movePage. A place outside the list is refused; a drop at the same place changes nothing.
export function reorderPages(document, from, to) {
  const pages = pagesOf(document);
  if (!pages[from]) return { error: "No such page." };
  if (!Number.isInteger(to) || to < 0 || to >= pages.length) return { error: "No such place for the page." };
  if (from === to) return { document };
  const moved = [...pages];
  const [page] = moved.splice(from, 1);
  moved.splice(to, 0, page);
  return { document: withPages(document, moved) };
}

// The place a page takes when it is dropped in front of the row `target` (the rows are
// numbered before the move). Taking the page out shifts the rows below it, so a drop just
// after its own row lands one place earlier.
export function pageDropIndex(from, target) {
  return target > from ? target - 1 : target;
}

// The first place, scanning from the top, where a box of this size fits on the screen.
// Two passes, as layout.free_spot: first on a grid of 5 pixels, which gives tidy
// positions when there is room, then pixel by pixel for a tight fit.
export function freeSpot(widgets, width, height, catalog) {
  const screen = screenOf(catalog);
  const taken = widgets
    .map((widget) => boxOf(widget, catalog))
    .filter(Boolean);
  for (const step of [5, 1]) {
    for (let y = 0; y <= screen.height - height; y += step) {
      for (let x = 0; x <= screen.width - width; x += step) {
        const candidate = { x, y, width, height };
        if (!taken.some((box) => intersects(candidate, box))) return { x, y };
      }
    }
  }
  return null;
}

// A new identifier for a kind on a page: the kind's name, then the name with a number
// (clock, clock2, clock3...), as the former tkinter editor does.
export function nextWidgetId(widgets, kindName) {
  const ids = new Set(widgets.map((widget) => widget.id));
  let number = 1;
  let name = kindName;
  while (ids.has(name)) {
    number += 1;
    name = `${kindName}${number}`;
  }
  return name;
}

// Replaces the widgets of one page, leaving the other pages as they are.
function withWidgets(document, pageIndex, widgets) {
  return withPages(document, pagesOf(document).map((page, index) => (
    index === pageIndex ? { ...page, widgets } : page
  )));
}

function pageWidgets(document, pageIndex) {
  const page = pagesOf(document)[pageIndex];
  return page ? page.widgets || [] : null;
}

// Adds a widget of a kind to a page, where it fits, with the catalog's default options.
export function addWidget(document, pageIndex, kindName, catalog, options = {}) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  const kind = kindOf(catalog, kindName);
  if (!kind) return { error: `Unknown kind of widget: "${kindName}".` };
  // The options given (from the add popup) replace the defaults; each one is checked as the
  // options panel checks it, so that an invalid value is refused before the widget exists.
  const chosen = { ...defaultOptions(catalog, kindName), ...options };
  for (const option of kind.options) {
    const problem = optionError(option, chosen[option.name]);
    if (problem) return { error: `${kind.label}: ${problem}` };
  }
  const spot = freeSpot(widgets, kind.width, kind.height, catalog);
  if (!spot) return { error: "The screen has no free room left for this widget. Remove or move a widget, then try again." };
  const widget = {
    id: nextWidgetId(widgets, kindName),
    type: kindName,
    x: spot.x,
    y: spot.y,
    options: chosen,
  };
  return { document: withWidgets(document, pageIndex, [...widgets, widget]) };
}

export function removeWidget(document, pageIndex, widgetId) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  if (!widgets.some((widget) => widget.id === widgetId)) return { error: `No widget called "${widgetId}".` };
  return { document: withWidgets(document, pageIndex, widgets.filter((widget) => widget.id !== widgetId)) };
}

// --- Layout: magnet, swap, snapping ----------------------------------------
//
// The rules of the tkinter layout editor (usb_dashboard/layout.py),
// applied to the widgets of one page. Boxes are kept in a Map from widget id to its rectangle,
// in the order of the widget list, which is the order the tkinter code uses too.

// The distance, in screen pixels, under which a dragged widget sticks to an edge.
export const SNAP = 4;

// The widgets of a page as a Map id -> rectangle, skipping kinds the catalog does not know.
function boxesOf(widgets, catalog) {
  const boxes = new Map();
  for (const widget of widgets) {
    const box = boxOf(widget, catalog);
    if (box) boxes.set(widget.id, box);
  }
  return boxes;
}

function displacement(a, b) {
  return Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
}

// Moves the widgets that overlap `moved` out of its way (layout.push). Each overlapped widget
// goes to the nearest free side that stays on the screen, and pushes what it now overlaps in
// turn. `moved` never moves. Returns the new Map, or null when there is no room for everybody.
export function pushBoxes(boxes, moved, screen) {
  // Work on a copy: the caller's layout is only replaced if the push succeeds.
  const result = new Map(boxes);
  const pending = [moved];
  let steps = 0;
  while (pending.length > 0) {
    steps += 1;
    if (steps > 100) return null; // a loop of widgets pushing each other
    const pusherName = pending.shift();
    const pusher = result.get(pusherName);
    for (const [name, box] of [...result.entries()]) {
      if (name === moved || name === pusherName || !intersects(pusher, box)) continue;
      // The four places just beside the pusher, keeping the other coordinate.
      const options = [
        { ...box, x: pusher.x + pusher.width, y: box.y },
        { ...box, x: pusher.x - box.width, y: box.y },
        { ...box, x: box.x, y: pusher.y + pusher.height },
        { ...box, x: box.x, y: pusher.y - box.height },
      ].filter((option) => insideScreen(option, screen));
      if (options.length === 0) return null;
      // The smallest displacement, so that widgets move as little as possible. The first of
      // equal candidates wins, as Python's min() does.
      result.set(name, options.reduce((best, option) => (
        displacement(option, box) < displacement(best, box) ? option : best)));
      pending.push(name);
    }
  }
  // Pushing one widget can land it on another that was not in the pusher's way.
  const list = [...result.values()];
  for (let i = 0; i < list.length; i += 1) {
    for (let j = i + 1; j < list.length; j += 1) {
      if (intersects(list[i], list[j])) return null;
    }
  }
  return result;
}

// The widget whose same-size box holds the centre of the dragged one, if any (a swap).
function swapTarget(boxes, name, box) {
  const centreX = box.x + box.width / 2;
  const centreY = box.y + box.height / 2;
  for (const [other, otherBox] of boxes) {
    if (other !== name && otherBox.width === box.width && otherBox.height === box.height
      && otherBox.x <= centreX && centreX < otherBox.x + otherBox.width
      && otherBox.y <= centreY && centreY < otherBox.y + otherBox.height) {
      return other;
    }
  }
  return null;
}

// Sticks the start or the end of a widget to the nearest edge within SNAP pixels.
// Returns the new start and the edge it stuck to (null when it did not).
export function snapAxis(start, length, edges) {
  let best = start;
  let guide = null;
  let distance = SNAP + 1;
  for (const edge of edges) {
    // Either side of the widget can meet the edge: its start or its end.
    for (const candidate of [edge, edge - length]) {
      if (Math.abs(candidate - start) < distance) {
        best = candidate;
        guide = edge;
        distance = Math.abs(candidate - start);
      }
    }
  }
  return distance <= SNAP ? { value: best, guide } : { value: start, guide: null };
}

// The edges a dragged widget can stick to on one axis: the screen's and the other widgets'.
function edgesOf(boxes, name, axis, screen) {
  const others = [...boxes.entries()].filter(([key]) => key !== name).map(([, box]) => box);
  if (axis === "x") {
    return [0, screen.width, ...others.flatMap((box) => [box.x, box.x + box.width])];
  }
  return [0, screen.height, ...others.flatMap((box) => [box.y, box.y + box.height])];
}

// Works out what a drop at (x, y) does, without changing anything: where the widget goes,
// which other widgets move with it, and the guide lines of the snapping. This is the
// former tkinter editor's drag_to, and the component shows it while the pointer moves, so that the
// user knows what will happen before letting go.
//
// Options: magnet (push the others aside and swap same-size widgets; off, the widget goes
// exactly where dropped and overlaps are left to validateDocument) and snap (stick to edges).
// Result: { positions: {id: {x, y}} for every widget that moves, swapped: id or null, guides }
// or { error } when there is no room (the widget then goes back where it was).
export function planMove(widgets, widgetId, x, y, catalog, { magnet = true, snap = false } = {}) {
  const screen = screenOf(catalog);
  const boxes = boxesOf(widgets, catalog);
  const start = boxes.get(widgetId);
  if (!start) return { error: `No widget called "${widgetId}".` };
  let left = x;
  let top = y;
  const guides = [];
  if (snap) {
    const horizontal = snapAxis(left, start.width, edgesOf(boxes, widgetId, "x", screen));
    const vertical = snapAxis(top, start.height, edgesOf(boxes, widgetId, "y", screen));
    left = horizontal.value;
    top = vertical.value;
    if (horizontal.guide !== null) guides.push({ axis: "x", at: horizontal.guide });
    if (vertical.guide !== null) guides.push({ axis: "y", at: vertical.guide });
  }
  // Kept on the screen whatever the pointer does, and whole pixels.
  const box = {
    ...start,
    x: Math.min(Math.max(Math.round(left), 0), screen.width - start.width),
    y: Math.min(Math.max(Math.round(top), 0), screen.height - start.height),
  };
  const moved = new Map(boxes);
  moved.set(widgetId, box);

  let result = moved;
  let swapped = null;
  if (magnet) {
    swapped = swapTarget(boxes, widgetId, box);
    if (swapped) {
      // Same sizes, so neither widget can overlap anything new.
      const other = boxes.get(swapped);
      result = new Map(boxes);
      result.set(widgetId, { ...start, x: other.x, y: other.y });
      result.set(swapped, { ...other, x: start.x, y: start.y });
    } else {
      result = pushBoxes(moved, widgetId, screen);
      if (!result) return { error: "No room here: the widget will go back where it was.", guides };
    }
  }
  const positions = {};
  for (const [id, after] of result) {
    const before = boxes.get(id);
    if (after.x !== before.x || after.y !== before.y) positions[id] = { x: after.x, y: after.y };
  }
  return { positions, swapped, guides, widgetId };
}

// A message that says what dropping a plan (from planMove) would do, in words.
export function describePlan(plan) {
  if (plan.error) return plan.error;
  if (plan.swapped) return `Release to swap with "${plan.swapped}".`;
  const pushed = Object.keys(plan.positions).filter((id) => id !== plan.widgetId && id !== plan.swapped);
  return pushed.length > 0 ? `Release to push aside: ${pushed.join(", ")}.` : "";
}

// Applies new positions to the widgets of a page (the result of planMove).
export function applyPositions(document, pageIndex, positions) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  return {
    document: withWidgets(document, pageIndex, widgets.map((widget) => (
      positions[widget.id] ? { ...widget, ...positions[widget.id] } : widget
    ))),
  };
}

// Moves a widget to a new top-left corner, as the layout editor does: the others move aside
// (magnet on) or the widget is placed exactly where asked (magnet off).
export function moveWidget(document, pageIndex, widgetId, x, y, catalog, options) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  const plan = planMove(widgets, widgetId, x, y, catalog, options);
  if (plan.error) return { error: plan.error };
  return applyPositions(document, pageIndex, plan.positions);
}

// Sets one option of a widget. Any value is accepted here, as the former tkinter editor does while
// the user types: the rules are checked by validateDocument before a save.
export function setOption(document, pageIndex, widgetId, name, value) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  if (!widgets.some((widget) => widget.id === widgetId)) return { error: `No widget called "${widgetId}".` };
  return {
    document: withWidgets(document, pageIndex, widgets.map((widget) => (
      widget.id === widgetId ? { ...widget, options: { ...widget.options, [name]: value } } : widget
    ))),
  };
}

// --- Sub-menus -------------------------------------------------------------

// The two sub-menus of the USB screen view: the pages (with their preview, widgets and
// options) and the shortcuts. The first one is the default.
export const USB_SECTIONS = ["pages", "shortcuts"];

// The sub-menu to show for a requested name. An unknown or missing name falls back to the
// first sub-menu, so that the view never opens on an empty screen.
export function sectionOf(name) {
  return USB_SECTIONS.includes(name) ? name : USB_SECTIONS[0];
}

// Arranges the widgets of a page automatically: in the order of the list, each one goes to the
// first free place on the screen where it fits (the same search as adding a widget). Nothing is
// overlapped and everything stays on the screen. Refused, with the widget named, when a widget
// has no room left. The positions are pixels, as before: only the place of each widget changes.
export function arrangeAutomatically(document, pageIndex, catalog) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  const placed = [];
  const positions = {};
  for (const widget of widgets) {
    const size = boxOf({ ...widget, x: 0, y: 0 }, catalog);
    if (!size) return { error: `${widget.id}: unknown kind of widget.` };
    const spot = freeSpot(placed, size.width, size.height, catalog);
    if (!spot) return { error: `No room left on this page for ${widget.id}.` };
    positions[widget.id] = spot;
    placed.push({ ...widget, ...spot });
  }
  return applyPositions(document, pageIndex, positions);
}

// How far a page row moves while another page is dragged, so that the list shows the order the
// drop would give before the pointer is released. `from` is the dragged row, `target` the place it
// would be dropped in front of (the rows above the pointer, as the drag counts them), `step` the
// distance between two rows. The dragged row itself follows the pointer, so it is not here.
export function rowShift(number, from, target, step) {
  if (number === from || !Number.isFinite(step)) return 0;
  if (from < target && number > from && number < target) return -step;
  if (target < from && number >= target && number < from) return step;
  return 0;
}

// Sets all the options of a widget at once, as the options popup confirms them. Every option is
// checked as the add popup checks it: an invalid value is refused and nothing changes.
export function setWidgetOptions(document, pageIndex, widgetId, options, catalog) {
  const widgets = pageWidgets(document, pageIndex);
  if (!widgets) return { error: "No such page." };
  const widget = widgets.find((item) => item.id === widgetId);
  if (!widget) return { error: `No widget called "${widgetId}".` };
  const kind = kindOf(catalog, widget.type);
  if (!kind) return { error: `Unknown kind of widget: "${widget.type}".` };
  for (const option of kind.options) {
    const problem = optionError(option, options[option.name]);
    if (problem) return { error: `${kind.label}: ${problem}` };
  }
  return {
    document: withWidgets(document, pageIndex, widgets.map((item) => (
      item.id === widgetId ? { ...item, options: { ...item.options, ...options } } : item
    ))),
  };
}

// Sorts the keys of every object, so that two documents with the same content compare equal.
function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, canonical(value[key])]));
  }
  return value;
}

// True when the pages and the shortcuts already are the defaults: Use defaults then has nothing to
// change, so its button stays off.
export function isDefaultDocument(document, catalog) {
  const defaults = useDefaults(document, catalog).document;
  const current = { hotkeys: document.hotkeys || {}, pages: document.pages };
  return JSON.stringify(canonical({ hotkeys: defaults.hotkeys, pages: defaults.pages }))
    === JSON.stringify(canonical(current));
}
