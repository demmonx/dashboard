import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  arrangeAutomatically,
  rowShift,
  addPage,
  addWidget,
  setWidgetOptions,
  isDefaultDocument,
  useDefaults,
  applyPositions,
  boxOf,
  defaultOptions,
  describePlan,
  freeSpot,
  hotkeyError,
  hotkeyErrors,
  idRegExp,
  intersects,
  screenOf,
  layoutErrors,
  moveWidget,
  movePage,
  nextPageName,
  nextWidgetId,
  normalizeHotkey,
  optionError,
  pageDropIndex,
  planMove,
  pushBoxes,
  removePage,
  removeWidget,
  renamePage,
  reorderPages,
  setHotkey,
  setOption,
  setPageHotkey,
  sectionOf,
  snapAxis,
  USB_SECTIONS,
  useDefaults,
  validateDocument,
  widgetErrors,
} from "../src/usbScreen.js";
import UsbScreen from "../src/components/UsbScreen.jsx";
import { WIDGET_ICONS } from "../src/icons.js";

// A small description with the same shape as usb_catalog.describe() (see its docstring).
const CATALOG = {
  screen: { width: 480, height: 320 },
  id_pattern: "[a-z][a-z0-9_]*$",
  widgets: [
    { name: "clock", label: "Clock", width: 240, height: 48, options: [
      { name: "timezone", label: "Time zone", kind: "timezone", default: "UTC", choices: [], minimum: 0, maximum: 0 },
      { name: "show_date", label: "Date", kind: "bool", default: true, choices: [], minimum: 0, maximum: 0 },
    ] },
    { name: "weather", label: "Weather", width: 240, height: 48, options: [
      { name: "city", label: "City", kind: "text", default: "London", choices: [], minimum: 0, maximum: 0 },
      { name: "latitude", label: "Latitude", kind: "text", default: "51.5074", choices: [], minimum: 0, maximum: 0 },
      { name: "longitude", label: "Longitude", kind: "text", default: "-0.1278", choices: [], minimum: 0, maximum: 0 },
    ] },
    { name: "graph", label: "History graph", width: 233, height: 97, options: [
      { name: "metric", label: "Value", kind: "choice", default: "cpu", choices: ["cpu", "gpu", "ram", "net_down", "net_up"], minimum: 0, maximum: 0 },
      { name: "minutes", label: "Minutes shown", kind: "int", default: "10", choices: [], minimum: 1, maximum: 60 },
    ] },
    { name: "disk", label: "Disk", width: 233, height: 53, options: [
      { name: "drive", label: "Drive", kind: "text", default: "C:", choices: [], minimum: 0, maximum: 0 },
    ] },
    { name: "rss", label: "News feed", width: 471, height: 200, options: [
      { name: "url", label: "Feed address", kind: "text", default: "https://feeds.example/rss.xml", choices: [], minimum: 0, maximum: 0 },
    ] },
    { name: "network", label: "Network", width: 471, height: 35, options: [] },
    { name: "audio", label: "Audio", width: 471, height: 68, options: [] },
  ],
  palette: [
    { name: "bg", label: "Background", default: "#0a0e11" },
    { name: "accent", label: "Accent", default: "#ff6b1a" },
  ],
  hotkeys: [
    { action: "next_page", label: "Next page", group: "Pages", default: "ctrl+alt+right" },
    { action: "previous_page", label: "Previous page", group: "Pages", default: "ctrl+alt+left" },
    { action: "timer_toggle", label: "Start / pause (one key)", group: "Timer", default: "" },
  ],
  // The names hotkeys.py accepts (usb_catalog.describe sends them sorted; the order is not used).
  keys: ["left", "right", "up", "down", "space", "tab", "home", "end", "a", "b", "x", "1", "f1", "f24"],
  modifiers: ["alt", "control", "ctrl", "shift", "win"],
  default_pages: [
    { name: "Main", hotkey: "ctrl+alt+1", widgets: [
      { id: "clock", type: "clock", x: 0, y: 0, options: { timezone: "UTC", show_date: true } },
    ] },
  ],
};

// The document as GET /settings returns it: two pages, widgets laid out without overlaps.
function documentWith(pages) {
  return { version: 1, colors: {}, hotkeys: {}, web: {}, pages };
}

const MAIN = {
  name: "Main",
  hotkey: "",
  widgets: [
    { id: "clock", type: "clock", x: 0, y: 0, options: { timezone: "UTC", show_date: true } },
    { id: "network", type: "network", x: 5, y: 210, options: {} },
  ],
};

const CLOCK_OPTIONS = { timezone: "UTC", show_date: true };

describe("the catalog rules", () => {
  it("accepts the identifiers the server accepts", () => {
    const pattern = idRegExp(CATALOG);
    expect(pattern.test("clock2")).toBe(true);
    expect(pattern.test("2clock")).toBe(false);
    expect(pattern.test("Clock")).toBe(false);
    expect(pattern.test("clock-2")).toBe(false);
  });

  it("gives a widget the size of its kind", () => {
    expect(boxOf({ id: "a", type: "graph", x: 3, y: 4 }, CATALOG)).toEqual({ x: 3, y: 4, width: 233, height: 97 });
    expect(boxOf({ id: "a", type: "unknown", x: 0, y: 0 }, CATALOG)).toBeNull();
  });

  it("counts touching boxes as not overlapping", () => {
    expect(intersects({ x: 0, y: 0, width: 10, height: 10 }, { x: 10, y: 0, width: 10, height: 10 })).toBe(false);
    expect(intersects({ x: 0, y: 0, width: 10, height: 10 }, { x: 9, y: 9, width: 10, height: 10 })).toBe(true);
  });

  it("takes the defaults of a kind's options", () => {
    expect(defaultOptions(CATALOG, "graph")).toEqual({ metric: "cpu", minutes: "10" });
    expect(defaultOptions(CATALOG, "unknown")).toEqual({});
  });
});

describe("option values", () => {
  const minutes = CATALOG.widgets[2].options[1];
  const metric = CATALOG.widgets[2].options[0];
  const zone = CATALOG.widgets[0].options[0];
  const show = CATALOG.widgets[0].options[1];

  it("checks an int against its range", () => {
    expect(optionError(minutes, "10")).toBeNull();
    expect(optionError(minutes, " 60 ")).toBeNull();
    expect(optionError(minutes, "61")).toMatch(/between 1 and 60/);
    expect(optionError(minutes, "ten")).toMatch(/whole number/);
    expect(optionError(minutes, "2.5")).toMatch(/whole number/);
  });

  it("checks a choice against its values", () => {
    expect(optionError(metric, "ram")).toBeNull();
    expect(optionError(metric, "disk")).toMatch(/not one of/);
  });

  it("checks a time zone with the system's list", () => {
    expect(optionError(zone, "Europe/London")).toBeNull();
    expect(optionError(zone, "Mars/Olympus")).toMatch(/unknown time zone/);
  });

  it("checks that a yes or no option holds a boolean", () => {
    expect(optionError(show, false)).toBeNull();
    expect(optionError(show, "yes")).toMatch(/yes or no/);
  });
});

describe("widget rules", () => {
  it("refuses a weather widget with a latitude and no longitude", () => {
    const errors = widgetErrors({ id: "w", type: "weather", x: 0, y: 0, options: { city: "Paris", latitude: "48.8", longitude: "" } }, CATALOG);
    expect(errors.join(" ")).toMatch(/go together/);
  });

  it("accepts a decimal comma in the coordinates", () => {
    const errors = widgetErrors({ id: "w", type: "weather", x: 0, y: 0, options: { city: "Paris", latitude: "48,85", longitude: "2,35" } }, CATALOG);
    expect(errors).toEqual([]);
  });

  it("refuses a feed address that is not web", () => {
    const errors = widgetErrors({ id: "news", type: "rss", x: 0, y: 200, options: { url: "file:///etc/hosts" } }, CATALOG);
    expect(errors.join(" ")).toMatch(/http/);
  });

  it("refuses a drive that is not a letter", () => {
    expect(widgetErrors({ id: "d", type: "disk", x: 0, y: 0, options: { drive: "Data" } }, CATALOG)[0]).toMatch(/invalid drive/);
    expect(widgetErrors({ id: "d", type: "disk", x: 0, y: 0, options: { drive: "D:\\" } }, CATALOG)).toEqual([]);
  });

  it("refuses an unknown kind", () => {
    expect(widgetErrors({ id: "x", type: "nope", x: 0, y: 0, options: {} }, CATALOG)[0]).toMatch(/unknown type/);
  });
});

describe("layout rules", () => {
  it("refuses a widget outside the screen", () => {
    const errors = layoutErrors([{ id: "a", type: "network", x: 460, y: 0, options: {} }], CATALOG);
    expect(errors[0]).toMatch(/outside the screen/);
  });

  it("reports an overlap once", () => {
    const widgets = [
      { id: "a", type: "clock", x: 0, y: 0, options: {} },
      { id: "b", type: "clock", x: 100, y: 10, options: {} },
    ];
    expect(layoutErrors(widgets, CATALOG)).toEqual(['layout: widgets overlap: "a" and "b"']);
  });
});

describe("validateDocument", () => {
  it("accepts a valid document", () => {
    expect(validateDocument(documentWith([MAIN]), CATALOG)).toEqual([]);
  });

  it("refuses a document without pages, or pages with the same name", () => {
    expect(validateDocument(documentWith([]), CATALOG)).toContain("there must be at least one page");
    expect(validateDocument(documentWith([MAIN, { ...MAIN }]), CATALOG).join(" ")).toMatch(/two pages are called "Main"/);
  });

  it("names the page of each error", () => {
    const broken = { ...MAIN, widgets: [{ id: "clock", type: "clock", x: 0, y: 0, options: { timezone: "Nowhere/X", show_date: true } }] };
    const errors = validateDocument(documentWith([broken]), CATALOG);
    expect(errors[0]).toMatch(/page "Main"/);
    expect(errors[0]).toMatch(/unknown time zone/);
  });

  it("refuses a shortcut that cannot work, and leaves a valid one alone", () => {
    const doc = { ...documentWith([MAIN]), hotkeys: { next_page: "a", previous_page: "alt+control+right", timer_toggle: "" } };
    const errors = validateDocument(doc, CATALOG);
    expect(errors.some((error) => /"Next page": invalid shortcut/.test(error))).toBe(true);
    expect(errors.some((error) => /used for both/.test(error))).toBe(false);
  });
});

describe("pages", () => {
  it("adds a page with the next free name", () => {
    const result = addPage(documentWith([MAIN]));
    expect(result.document.pages.map((page) => page.name)).toEqual(["Main", "Page 2"]);
    expect(result.document.pages[1]).toEqual({ name: "Page 2", hotkey: "", widgets: [] });
  });

  it("refuses an empty or taken name", () => {
    expect(addPage(documentWith([MAIN]), "  ").error).toMatch(/needs a name/);
    expect(addPage(documentWith([MAIN]), "Main").error).toMatch(/already called/);
  });

  it("names the next page after the ones that exist", () => {
    expect(nextPageName(documentWith([MAIN, { name: "Page 2", hotkey: "", widgets: [] }]))).toBe("Page 3");
  });

  it("renames a page, trimming the name", () => {
    const result = renamePage(documentWith([MAIN]), 0, "  Home ");
    expect(result.document.pages[0].name).toBe("Home");
  });

  it("keeps at least one page", () => {
    expect(removePage(documentWith([MAIN]), 0).error).toMatch(/at least one page/);
    const two = documentWith([MAIN, { name: "Games", hotkey: "", widgets: [] }]);
    expect(removePage(two, 0).document.pages.map((page) => page.name)).toEqual(["Games"]);
  });

  it("moves a page up and down, and stays put past the ends", () => {
    const two = documentWith([MAIN, { name: "Games", hotkey: "", widgets: [] }]);
    expect(movePage(two, 1, -1).document.pages.map((page) => page.name)).toEqual(["Games", "Main"]);
    expect(movePage(two, 0, -1).document).toEqual(two);
  });

  it("refuses a rename to a taken, empty or too long name", () => {
    const two = documentWith([MAIN, { name: "Games", hotkey: "", widgets: [] }]);
    expect(renamePage(two, 1, "Main").error).toMatch(/already called/);
    expect(renamePage(two, 1, "   ").error).toMatch(/needs a name/);
    expect(renamePage(two, 1, "x".repeat(61)).error).toMatch(/longer than 60/);
    expect(renamePage(two, 1, "Games").error).toBeUndefined();
  });

  it("refuses a new page with a name that is too long", () => {
    expect(addPage(documentWith([MAIN]), "x".repeat(61)).error).toMatch(/longer than 60/);
  });

  it("moves a page forward, backward, and refuses a drop out of the list", () => {
    const three = documentWith([
      { name: "A", hotkey: "", widgets: [] },
      { name: "B", hotkey: "", widgets: [] },
      { name: "C", hotkey: "", widgets: [] },
    ]);
    const names = (doc) => doc.pages.map((page) => page.name);
    expect(names(reorderPages(three, 0, 2).document)).toEqual(["B", "C", "A"]);
    expect(names(reorderPages(three, 2, 0).document)).toEqual(["C", "A", "B"]);
    expect(reorderPages(three, 1, 1).document).toEqual(three);
    expect(reorderPages(three, 0, 3).error).toMatch(/No such place/);
    expect(reorderPages(three, 0, -1).error).toMatch(/No such place/);
    expect(reorderPages(three, 7, 0).error).toMatch(/No such page/);
  });

  it("turns the row of a drop into the final place of the page", () => {
    // Dropped in front of row 2 when the page comes from row 0: it ends at place 1.
    expect(pageDropIndex(0, 2)).toBe(1);
    expect(pageDropIndex(2, 0)).toBe(0);
    // Dropped just under its own row, or in front of the row below it: nothing moves.
    expect(pageDropIndex(1, 1)).toBe(1);
    expect(pageDropIndex(1, 2)).toBe(1);
    // Dropped after the last row: the page goes to the end.
    expect(pageDropIndex(0, 3)).toBe(2);
  });

  it("sets the shortcut that jumps to a page, leaving the others", () => {
    const two = documentWith([MAIN, { name: "Games", hotkey: "", widgets: [] }]);
    const result = setPageHotkey(two, 1, "ctrl+alt+2");
    expect(result.document.pages.map((page) => page.hotkey)).toEqual(["", "ctrl+alt+2"]);
    expect(setPageHotkey(two, 5, "ctrl+alt+2").error).toMatch(/No such page/);
  });

  it("never changes the document it is given", () => {
    const original = documentWith([MAIN]);
    const snapshot = JSON.parse(JSON.stringify(original));
    addPage(original);
    renamePage(original, 0, "Home");
    removePage(documentWith([MAIN, { name: "B", hotkey: "", widgets: [] }]), 0);
    expect(original).toEqual(snapshot);
  });
});

describe("widgets", () => {
  it("finds a free spot for a new widget, scanning from the top left", () => {
    expect(freeSpot([], 240, 48, CATALOG)).toEqual({ x: 0, y: 0 });
    const spot = freeSpot([{ id: "clock", type: "clock", x: 0, y: 0, options: {} }], 240, 48, CATALOG);
    expect(spot).toEqual({ x: 240, y: 0 });
  });

  it("reports when there is no room", () => {
    const full = [{ id: "news", type: "rss", x: 0, y: 0, options: {} }, { id: "net", type: "network", x: 0, y: 200, options: {} }];
    expect(freeSpot(full, 471, 200, CATALOG)).toBeNull();
  });

  it("names a new widget after its kind, then with a number", () => {
    expect(nextWidgetId([], "clock")).toBe("clock");
    expect(nextWidgetId([{ id: "clock" }], "clock")).toBe("clock2");
    expect(nextWidgetId([{ id: "clock" }, { id: "clock2" }], "clock")).toBe("clock3");
  });

  it("adds a widget where it fits, with its default options", () => {
    const result = addWidget(documentWith([MAIN]), 0, "graph", CATALOG);
    const added = result.document.pages[0].widgets.at(-1);
    expect(added).toMatchObject({ id: "graph", type: "graph", options: { metric: "cpu", minutes: "10" } });
    expect(validateDocument(result.document, CATALOG)).toEqual([]);
  });

  it("refuses an unknown kind or page", () => {
    expect(addWidget(documentWith([MAIN]), 0, "nope", CATALOG).error).toMatch(/Unknown kind/);
    expect(addWidget(documentWith([MAIN]), 4, "graph", CATALOG).error).toMatch(/No such page/);
  });

  it("removes a widget", () => {
    const result = removeWidget(documentWith([MAIN]), 0, "network");
    expect(result.document.pages[0].widgets.map((widget) => widget.id)).toEqual(["clock"]);
    expect(removeWidget(documentWith([MAIN]), 0, "gone").error).toMatch(/No widget called/);
  });

  it("sets an option and keeps the others", () => {
    const result = setOption(documentWith([MAIN]), 0, "clock", "show_date", false);
    expect(result.document.pages[0].widgets[0].options).toEqual({ timezone: "UTC", show_date: false });
  });
});

describe("moving widgets (the magnet, swaps and snapping)", () => {
  const twoClocks = documentWith([{ name: "Main", hotkey: "", widgets: [
    { id: "clock", type: "clock", x: 0, y: 0, options: CLOCK_OPTIONS },
    { id: "clock2", type: "clock", x: 240, y: 0, options: CLOCK_OPTIONS },
  ] }]);

  it("moves a widget to a free place", () => {
    const result = moveWidget(documentWith([MAIN]), 0, "clock", 240.4, 0, CATALOG);
    expect(result.document.pages[0].widgets[0]).toMatchObject({ x: 240, y: 0 });
  });

  it("keeps a widget on the screen by clamping its position", () => {
    const result = moveWidget(documentWith([MAIN]), 0, "clock", 460, 0, CATALOG);
    expect(result.document.pages[0].widgets[0]).toMatchObject({ x: 240, y: 0 });
  });

  it("pushes the widgets in the way aside, as the magnet does", () => {
    // Dropped low enough that its centre is not on the other clock (that would be a swap).
    const result = moveWidget(twoClocks, 0, "clock", 200, 30, CATALOG);
    const moved = Object.fromEntries(result.document.pages[0].widgets.map((widget) => [widget.id, widget]));
    expect(moved.clock).toMatchObject({ x: 200, y: 30 });
    expect(moved.clock2).toMatchObject({ x: 240, y: 78 });
    expect(validateDocument(result.document, CATALOG)).toEqual([]);
  });

  it("places the widget where dropped, overlaps included, when the magnet is off", () => {
    const result = moveWidget(twoClocks, 0, "clock", 200, 0, CATALOG, { magnet: false });
    expect(result.document.pages[0].widgets[1]).toMatchObject({ x: 240, y: 0 });
    expect(validateDocument(result.document, CATALOG).join(" ")).toMatch(/overlap/);
  });

  it("swaps two widgets of the same size when one is dropped on the other", () => {
    const plan = planMove(twoClocks.pages[0].widgets, "clock", 200, 10, CATALOG);
    expect(plan.swapped).toBe("clock2");
    expect(plan.positions).toEqual({ clock: { x: 240, y: 0 }, clock2: { x: 0, y: 0 } });
    expect(describePlan({ ...plan, widgetId: "clock" })).toBe('Release to swap with "clock2".');
  });

  it("refuses a push that leaves a widget with no room, and reports it", () => {
    const packed = [
      { id: "news", type: "rss", x: 0, y: 0, options: {} },
      { id: "net", type: "network", x: 0, y: 200, options: {} },
    ];
    const plan = planMove(packed, "net", 0, 150, CATALOG);
    expect(plan.error).toMatch(/No room here/);
    expect(describePlan(plan)).toMatch(/No room here/);
  });

  it("sticks a widget to a nearby screen edge when snapping is on", () => {
    // Only the clock: the network's edge at x=5 would be a closer snap target.
    const lone = [{ id: "clock", type: "clock", x: 0, y: 0, options: CLOCK_OPTIONS }];
    const plan = planMove(lone, "clock", 3, 100, CATALOG, { snap: true });
    expect(plan.positions.clock).toEqual({ x: 0, y: 100 });
    expect(plan.guides).toEqual([{ axis: "x", at: 0 }]);
  });

  it("does not snap a widget that is far from every edge", () => {
    expect(snapAxis(100, 240, [0, 480])).toEqual({ value: 100, guide: null });
    expect(snapAxis(2, 240, [0, 480])).toEqual({ value: 0, guide: 0 });
  });

  it("pushes a widget the smallest distance: here down, not to the right", () => {
    const boxes = new Map([
      ["a", { x: 0, y: 0, width: 240, height: 48 }],
      ["b", { x: 100, y: 0, width: 240, height: 48 }],
    ]);
    const pushed = pushBoxes(boxes, "a", { width: 480, height: 320 });
    expect(pushed.get("b")).toEqual({ x: 100, y: 48, width: 240, height: 48 });
  });

  it("applies the positions of a plan to the page only", () => {
    const result = applyPositions(documentWith([MAIN]), 0, { clock: { x: 5, y: 5 } });
    expect(result.document.pages[0].widgets[0]).toMatchObject({ x: 5, y: 5 });
  });
});

describe("shortcuts", () => {
  it("writes a shortcut in one canonical spelling", () => {
    expect(normalizeHotkey("Ctrl + Alt + Right", CATALOG)).toEqual({ canonical: "alt+ctrl+right" });
    expect(normalizeHotkey("control+x", CATALOG)).toEqual({ canonical: "ctrl+x" });
  });

  it("refuses a bare key, an unknown modifier, an unknown key and an empty part", () => {
    expect(normalizeHotkey("a", CATALOG).error).toMatch(/add a modifier/);
    expect(normalizeHotkey("hyper+a", CATALOG).error).toMatch(/unknown modifier "hyper"/);
    expect(normalizeHotkey("ctrl+q", CATALOG).error).toMatch(/unknown key "q"/);
    expect(normalizeHotkey("ctrl+", CATALOG).error).toMatch(/invalid shortcut/);
  });

  it("accepts an empty field as no shortcut", () => {
    expect(hotkeyError("", CATALOG)).toBeNull();
    expect(hotkeyError("ctrl+f24", CATALOG)).toBeNull();
    expect(hotkeyError("ctrl+f25", CATALOG)).toMatch(/unknown key/);
  });

  it("refuses two shortcuts for the same key press, whatever the spelling", () => {
    const doc = { ...documentWith([MAIN]), hotkeys: { next_page: "ctrl+alt+right", previous_page: "alt+control+right" } };
    const errors = hotkeyErrors(doc, CATALOG);
    expect(errors).toEqual(['shortcut "alt+control+right" is used for both "Next page" and "Previous page"']);
  });

  it("refuses a page shortcut that another action already uses", () => {
    const doc = { ...documentWith([{ ...MAIN, hotkey: "ctrl+alt+right" }]), hotkeys: { next_page: "ctrl+alt+right" } };
    expect(hotkeyErrors(doc, CATALOG)[0]).toMatch(/used for both "Next page" and page "Main"/);
  });

  it("sets a global shortcut without checking it while typing", () => {
    const result = setHotkey(documentWith([MAIN]), "timer_toggle", "ctrl+");
    expect(result.document.hotkeys.timer_toggle).toBe("ctrl+");
  });
});

describe("Use defaults", () => {
  it("puts back the pages and shortcuts of the defaults, and keeps the colours and the rest", () => {
    const doc = {
      version: 1,
      colors: { bg: "#ffffff" },
      hotkeys: { next_page: "" },
      web: { displays: ["keep"] },
      pages: [MAIN, { name: "Games", hotkey: "", widgets: [] }],
    };
    const result = useDefaults(doc, CATALOG).document;
    expect(result.pages).toEqual(CATALOG.default_pages);
    // The colours are kept: they belong to the Configuration view.
    expect(result.colors).toEqual({ bg: "#ffffff" });
    expect(result.hotkeys).toEqual({ next_page: "ctrl+alt+right", previous_page: "ctrl+alt+left", timer_toggle: "" });
    expect(result.web).toEqual({ displays: ["keep"] });
    expect(result.version).toBe(1);
  });

  it("does not share its pages with the catalog it copies them from", () => {
    const result = useDefaults(documentWith([MAIN]), CATALOG).document;
    result.pages[0].widgets.push({ id: "x", type: "clock", x: 0, y: 0, options: {} });
    expect(CATALOG.default_pages[0].widgets).toHaveLength(1);
  });
});

describe("the sub-menus", () => {
  it("lists the Pages and Shortcuts sub-menus, Pages first", () => {
    expect(USB_SECTIONS).toEqual(["pages", "shortcuts"]);
  });

  it("keeps a known sub-menu and falls back to Pages for any other name", () => {
    expect(sectionOf("shortcuts")).toBe("shortcuts");
    expect(sectionOf("pages")).toBe("pages");
    expect(sectionOf("colours")).toBe("pages");
    expect(sectionOf(undefined)).toBe("pages");
  });
});

describe("the view module", () => {
  it("gives each widget kind of the screen its own icon, and the generic one stays for the rest", () => {
    for (const type of ["clock", "weather", "forecast", "cpu", "gpu", "ram", "disk", "network", "audio", "graph", "processes", "timer", "rss"]) {
      expect(typeof WIDGET_ICONS[type]).toBe("object");
    }
    expect(WIDGET_ICONS.unknown).toBeUndefined();
  });

  it("loads, so that its JSX compiles and its default export is the component", () => {
    expect(typeof UsbScreen).toBe("function");
  });

  it("opens on the Pages sub-menu: the preview and the page list, not the shortcuts", () => {
    const html = renderToStaticMarkup(createElement(UsbScreen, {
      settings: documentWith([MAIN]),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
    }));
    expect(html).toContain('aria-label="USB screen sections"');
    expect(html).toContain("Pages");
    expect(html).toContain("Shortcuts");
    expect(html).toContain('class="usb-screen"');
    expect(html).not.toContain("Next page");
    // The colours are edited in the Theme view, not here.
    expect(html).not.toContain("Colours");
    expect(html).toContain("Use defaults");
  });

  it("shows the shortcuts and their page fields in the Shortcuts sub-menu, without the preview", () => {
    const html = renderToStaticMarkup(createElement(UsbScreen, {
      settings: documentWith([MAIN]),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
      initialSection: "shortcuts",
    }));
    expect(html).toContain("Next page");
    expect(html).toContain("Go to page: Main");
    expect(html).toContain("Start / pause (one key)");
    expect(html).not.toContain('class="usb-screen"');
    // The save bar is shared by both sub-menus.
    expect(html).not.toContain("Save the USB screen");
  });

  it("gives the aspect ratio to the drawing itself, so that the drawing has a height", () => {
    const html = renderToStaticMarkup(createElement(UsbScreen, {
      settings: documentWith([MAIN]),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
    }));
    // The ratio on the drawing, not on the section: the drawing's children are all absolute.
    expect(html).toMatch(/class="usb-screen"[^>]*aspect-ratio/);
    expect(html).not.toMatch(/class="usb-view[^"]*"[^>]*aspect-ratio/);
  });

  it("draws the add and remove actions as icons with an accessible name, and the moves in the warning colour", () => {
    const html = renderToStaticMarkup(createElement(UsbScreen, {
      settings: documentWith([MAIN]),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
    }));
    expect(html).toContain('aria-label="Add page"');
    expect(html).toContain('aria-label="Edit page"');
    expect(html).toContain('aria-label="Add widget"');
    expect(html).toContain('aria-label="Remove page"');
    // The shared action classes: add green, edit yellow, remove red, the same size (actions.css).
    expect(html).toContain('action action-add');
    expect(html).toContain('class="action action-edit"');
    expect(html).toContain('action action-remove');
    expect(html).toContain('class="usb-arrange"');
    // The visible text is gone from the icon buttons; only the accessible name remains.
    expect(html).not.toContain(">Add page<");
    expect(html).not.toContain(">Add widget<");
    expect(html).not.toContain(">Remove this page<");
  });

  it("no longer shows the Move buttons nor the inline rename field", () => {
    const html = renderToStaticMarkup(createElement(UsbScreen, {
      settings: documentWith([MAIN]),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
    }));
    expect(html).not.toContain("Move up");
    expect(html).not.toContain("Move down");
    expect(html).not.toContain("Move up");
    expect(html).not.toContain("Move down");
    expect(html).not.toContain("Name of the page");
    expect(html).not.toContain(">Rename<");
  });

  it("shows neither the magnet and snapping switches nor the size caption: both stay on", () => {
    const html = renderToStaticMarkup(createElement(UsbScreen, {
      settings: documentWith([MAIN]),
      catalog: CATALOG,
      onSave: () => {},
      saving: false,
    }));
    expect(html).not.toContain("move aside");
    expect(html).not.toContain("swaps them");
    expect(html).not.toContain("Magnet");
    expect(html).not.toContain("Snap to edges");
    expect(html).not.toContain("Snapping: edges");
    expect(html).not.toContain("Drag a box to move it");
  });
});

describe("arranging a page automatically", () => {
  it("places every widget on the screen, without overlapping, in the order of the list", () => {
    const document = documentWith([MAIN]);
    const result = arrangeAutomatically(document, 0, CATALOG);
    expect(result.error).toBeUndefined();
    const widgets = result.document.pages[0].widgets;
    expect(widgets[0]).toMatchObject({ x: 0, y: 0 });
    const boxes = widgets.map((widget) => boxOf(widget, CATALOG));
    for (const box of boxes) {
      expect(box.x + box.width).toBeLessThanOrEqual(screenOf(CATALOG).width);
      expect(box.y + box.height).toBeLessThanOrEqual(screenOf(CATALOG).height);
    }
    boxes.forEach((box, index) => {
      boxes.slice(index + 1).forEach((other) => expect(intersects(box, other)).toBe(false));
    });
  });

  it("refuses, naming the widget, when the page has no room left", () => {
    const many = Array.from({ length: 40 }, (_, index) => ({ id: `clock${index}`, type: "clock", x: 0, y: 0, options: {} }));
    const result = arrangeAutomatically(documentWith([{ ...MAIN, widgets: many }]), 0, CATALOG);
    expect(result.error).toMatch(/No room left on this page for clock/);
  });

  it("refuses an unknown page", () => {
    expect(arrangeAutomatically(documentWith([MAIN]), 5, CATALOG).error).toBe("No such page.");
  });
});

describe("the live order while a page is dragged", () => {
  it("moves the rows in between when a page is dragged down or up, and no others", () => {
    // Dragging row 0 below row 2: rows 1 and 2 move up, row 3 stays.
    expect(rowShift(1, 0, 3, 40)).toBe(-40);
    expect(rowShift(2, 0, 3, 40)).toBe(-40);
    expect(rowShift(3, 0, 3, 40)).toBe(0);
    // Dragging row 3 above row 1: rows 1 and 2 move down.
    expect(rowShift(1, 3, 1, 40)).toBe(40);
    expect(rowShift(2, 3, 1, 40)).toBe(40);
    expect(rowShift(0, 3, 1, 40)).toBe(0);
    // Dropped where it already is: nothing moves.
    expect(rowShift(1, 1, 1, 40)).toBe(0);
    expect(rowShift(2, 1, 2, 40)).toBe(0);
  });

  it("moves nothing before the row distances are known", () => {
    expect(rowShift(1, 0, 3, Infinity)).toBe(0);
  });
});

describe("adding a widget with the options chosen in its popup", () => {
  it("takes the options given instead of the defaults", () => {
    const result = addWidget(documentWith([MAIN]), 0, "graph", CATALOG, { minutes: "30" });
    expect(result.error).toBeUndefined();
    const added = result.document.pages[0].widgets.at(-1);
    expect(added.options).toMatchObject({ metric: "cpu", minutes: "30" });
  });

  it("keeps the defaults for the options not given", () => {
    const result = addWidget(documentWith([MAIN]), 0, "graph", CATALOG);
    expect(result.document.pages[0].widgets.at(-1).options.minutes).toBe("10");
  });

  it("refuses an invalid option, naming the kind, before the widget exists", () => {
    const result = addWidget(documentWith([MAIN]), 0, "graph", CATALOG, { minutes: "0" });
    expect(result.error).toMatch(/^History graph: /);
    expect(result.document).toBeUndefined();
  });
});

describe("setting all the options of a widget at once", () => {
  it("sets the options given and keeps the others", () => {
    const base = addWidget(documentWith([MAIN]), 0, "graph", CATALOG).document;
    const result = setWidgetOptions(base, 0, "graph", { minutes: "25", metric: "gpu" }, CATALOG);
    expect(result.error).toBeUndefined();
    const graph = result.document.pages[0].widgets.find((widget) => widget.id === "graph");
    expect(graph.options).toMatchObject({ metric: "gpu", minutes: "25" });
  });

  it("refuses an invalid value and changes nothing", () => {
    const base = addWidget(documentWith([MAIN]), 0, "graph", CATALOG).document;
    const result = setWidgetOptions(base, 0, "graph", { minutes: "0" }, CATALOG);
    expect(result.error).toMatch(/^History graph: /);
    expect(result.document).toBeUndefined();
  });
});

describe("telling whether the document is the default one", () => {
  it("is true for the default pages and shortcuts, whatever the key order", () => {
    const defaults = useDefaults(documentWith([MAIN]), CATALOG).document;
    expect(isDefaultDocument(defaults, CATALOG)).toBe(true);
  });

  it("is false once a widget has moved", () => {
    const defaults = useDefaults(documentWith([MAIN]), CATALOG).document;
    const moved = JSON.parse(JSON.stringify(defaults));
    moved.pages[0].widgets[0].x += 10;
    expect(isDefaultDocument(moved, CATALOG)).toBe(false);
  });
});
