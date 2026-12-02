import { describe, expect, it } from "vitest";
import { clampPage, swipeDirection, SWIPE_MIN_DISTANCE } from "../../src/lib/pages.js";
import { readLocked, writeLocked, LOCK_KEY } from "../../src/hooks/useLock.js";
import {
  addDisplay,
  addPage,
  displayPageOf,
  displaysOnPage,
  emptyWeb,
  pageCountOf,
  removePage,
  setDisplayPage,
  setLayout,
  setPageLayout,
  PAGES_MAX,
} from "../../src/lib/settings.js";

// A web section with the given number of pages and one display per page.
function paged(count) {
  let web = { ...emptyWeb(), pages: count };
  for (let page = 0; page < count; page += 1) {
    web = addDisplay(web, { kind: "processor", options: {} }, page);
  }
  return web;
}

describe("page count and pages of displays", () => {
  it("gives one page when the section holds no usable value", () => {
    expect(pageCountOf(emptyWeb())).toBe(1);
    expect(pageCountOf({})).toBe(1);
    expect(pageCountOf({ pages: 0 })).toBe(1);
    expect(pageCountOf({ pages: 9 })).toBe(1);
    expect(pageCountOf({ pages: "2" })).toBe(1);
  });

  it("keeps a stored count from 1 to 5", () => {
    expect(pageCountOf({ pages: 3 })).toBe(3);
  });

  it("puts a display without a page on page 0", () => {
    expect(displayPageOf({ id: "a" })).toBe(0);
    expect(displayPageOf({ id: "a", page: 2 })).toBe(2);
    expect(displayPageOf({ id: "a", page: -1 })).toBe(0);
    expect(displayPageOf(undefined)).toBe(0);
  });

  it("lists the displays of one page only", () => {
    const web = paged(3);
    expect(displaysOnPage(web, 1).map((display) => displayPageOf(display))).toEqual([1]);
    expect(displaysOnPage(web, 4)).toEqual([]);
  });
});

describe("addDisplay and pages", () => {
  it("gives a new display page 0 unless a page is given", () => {
    const first = addDisplay(emptyWeb(), { kind: "processor", options: {} });
    expect(first.displays[0].page).toBe(0);
    const second = addDisplay(emptyWeb(), { kind: "processor", options: {} }, 2);
    expect(second.displays[0].page).toBe(2);
  });
});

describe("setDisplayPage", () => {
  it("moves a display to an existing page", () => {
    const web = paged(3);
    const { web: moved } = setDisplayPage(web, web.displays[0].id, 2);
    expect(displayPageOf(moved.displays[0])).toBe(2);
    expect(web.displays[0].page).toBe(0);
  });

  it("refuses a page outside the pages that exist", () => {
    const web = paged(2);
    expect(setDisplayPage(web, web.displays[0].id, 2).error).toMatch(/1 to 2/);
    expect(setDisplayPage(web, web.displays[0].id, -1).error).toMatch(/1 to 2/);
    expect(setDisplayPage(web, web.displays[0].id, 0.5).error).toMatch(/1 to 2/);
  });
});

describe("addPage", () => {
  it("adds a page at the end", () => {
    expect(addPage(paged(2)).web.pages).toBe(3);
  });

  it("refuses more than the maximum number of pages", () => {
    const full = { ...emptyWeb(), pages: PAGES_MAX };
    expect(addPage(full).error).toMatch(/at most 5/);
  });
});

describe("removePage", () => {
  it("removes the last page when it is empty", () => {
    // Only the first page holds a display, so the empty last page can go.
    const web = addDisplay({ ...emptyWeb(), pages: 2 }, { kind: "processor", options: {} }, 0);
    expect(removePage(web, 1).web.pages).toBe(1);
  });

  it("refuses the page while a display is on it", () => {
    expect(removePage(paged(2), 1).error).toMatch(/Move the displays/);
  });

  it("refuses any page but the last one", () => {
    const web = { ...emptyWeb(), pages: 3 };
    expect(removePage(web, 0).error).toMatch(/Only the last page/);
  });

  it("refuses to remove the only page", () => {
    expect(removePage(emptyWeb(), 0).error).toMatch(/at least one page/);
  });
});

describe("setPageLayout", () => {
  it("replaces the positions of the displays given and keeps the others", () => {
    let web = paged(2);
    const [a, b] = web.displays.map((display) => display.id);
    web = setLayout(web, "desktop", [
      { id: a, x: 0, y: 0, w: 4, h: 3 },
      { id: b, x: 4, y: 0, w: 4, h: 3 },
    ]);
    const next = setPageLayout(web, "desktop", [{ id: a, x: 8, y: 1, w: 4, h: 3 }]);
    expect(next.layouts.desktop).toEqual([
      { id: b, x: 4, y: 0, w: 4, h: 3 },
      { id: a, x: 8, y: 1, w: 4, h: 3 },
    ]);
  });
});

describe("clampPage", () => {
  it("keeps the index inside the pages that exist", () => {
    expect(clampPage(0, 3)).toBe(0);
    expect(clampPage(2, 3)).toBe(2);
    expect(clampPage(5, 3)).toBe(2);
    expect(clampPage(4, 1)).toBe(0);
  });

  it("gives the first page for a value that is not an index", () => {
    expect(clampPage(-1, 3)).toBe(0);
    expect(clampPage(1.5, 3)).toBe(0);
    expect(clampPage(undefined, 3)).toBe(0);
  });
});

describe("swipeDirection", () => {
  it("turns to the next page on a swipe to the left and to the previous one on a swipe to the right", () => {
    expect(swipeDirection(-120, 4)).toBe(-1);
    expect(swipeDirection(120, -6)).toBe(1);
  });

  it("ignores a move shorter than the minimum distance", () => {
    expect(swipeDirection(-(SWIPE_MIN_DISTANCE - 1), 0)).toBe(0);
    expect(swipeDirection(SWIPE_MIN_DISTANCE, 0)).toBe(1);
  });

  it("ignores a vertical scroll", () => {
    expect(swipeDirection(60, 200)).toBe(0);
  });

  it("ignores a swipe that started while a display was dragged", () => {
    expect(swipeDirection(-200, 0, { dragging: true })).toBe(0);
  });
});

describe("the lock", () => {
  // A stand-in for localStorage: a plain object with the two methods the lock uses.
  function memory(initial = {}) {
    const data = { ...initial };
    return {
      getItem: (key) => (key in data ? data[key] : null),
      setItem: (key, value) => { data[key] = String(value); },
      data,
    };
  }

  it("is locked by default", () => {
    expect(readLocked(memory())).toBe(true);
  });

  it("reads an explicit unlock", () => {
    expect(readLocked(memory({ [LOCK_KEY]: "false" }))).toBe(false);
    expect(readLocked(memory({ [LOCK_KEY]: "true" }))).toBe(true);
  });

  it("is locked when the storage throws", () => {
    const broken = { getItem: () => { throw new Error("denied"); } };
    expect(readLocked(broken)).toBe(true);
  });

  it("writes the state and ignores a storage that throws", () => {
    const store = memory();
    writeLocked(store, false);
    expect(store.data[LOCK_KEY]).toBe("false");
    const broken = { setItem: () => { throw new Error("denied"); } };
    expect(() => writeLocked(broken, true)).not.toThrow();
  });
});

import { forgetPosition, removeEmptyPages } from "../../src/lib/settings.js";
import { isBeyondRight, pointerX } from "../../src/lib/layouts.js";

describe("removing the empty pages", () => {
  const twoPages = (displays) => ({ feeds: [], places: [], displays, layouts: {}, pages: 3, refresh_seconds: 2 });

  it("removes only the empty pages and renumbers the displays", () => {
    const web = twoPages([
      { id: "a", kind: "processor", page: 0, options: {} },
      { id: "b", kind: "memory", page: 2, options: {} },
    ]);
    const result = removeEmptyPages(web);
    expect(result.web.pages).toBe(2);
    expect(result.web.displays.map((display) => display.page)).toEqual([0, 1]);
  });

  it("refuses when there is no empty page", () => {
    const web = twoPages([
      { id: "a", kind: "processor", page: 0, options: {} },
      { id: "b", kind: "memory", page: 1, options: {} },
      { id: "c", kind: "drive", page: 2, options: {} },
    ]);
    expect(removeEmptyPages(web).error).toMatch(/no empty page/);
  });

  it("keeps one page when the dashboard has a single empty page", () => {
    expect(removeEmptyPages({ ...twoPages([]), pages: 1 }).error).toMatch(/no empty page/);
  });
});

describe("moving a display to another page", () => {
  it("forgets the position of the display in every layout", () => {
    const web = { layouts: { desktop: [{ id: "a", x: 1, y: 0, w: 2, h: 2 }, { id: "b", x: 0, y: 0, w: 2, h: 2 }] } };
    expect(forgetPosition(web, "a").layouts.desktop).toEqual([{ id: "b", x: 0, y: 0, w: 2, h: 2 }]);
  });
});

describe("a drag beyond the right edge", () => {
  it("reads the horizontal position of a mouse or a touch", () => {
    expect(pointerX({ clientX: 30 })).toBe(30);
    expect(pointerX({ touches: [{ clientX: 12 }] })).toBe(12);
    expect(pointerX(undefined)).toBeUndefined();
  });

  it("is beyond the edge only past it", () => {
    expect(isBeyondRight(1001, 1000)).toBe(true);
    expect(isBeyondRight(1000, 1000)).toBe(false);
    expect(isBeyondRight(undefined, 1000)).toBe(false);
  });
});

import { trimEmptyLastPage } from "../../src/lib/settings.js";

describe("the last page after a removal", () => {
  it("drops an empty last page, and keeps a page that holds a display", () => {
    const web = { displays: [{ id: "a", kind: "memory", page: 0, options: {} }], layouts: {}, pages: 3 };
    expect(trimEmptyLastPage(web).pages).toBe(1);
    const kept = { ...web, displays: [...web.displays, { id: "b", kind: "drive", page: 2, options: {} }] };
    expect(trimEmptyLastPage(kept).pages).toBe(3);
  });

  it("never goes below one page", () => {
    expect(trimEmptyLastPage({ displays: [], layouts: {}, pages: 1 }).pages).toBe(1);
  });
});
