import { describe, expect, it } from "vitest";
import { applyDisplayOptions, addDisplay, emptyWeb, setLayout } from "../../src/lib/settings.js";

// A section with one processor on its desktop and tablet layouts, at a known place.
function sample() {
  let web = addDisplay(emptyWeb(), { kind: "processor", options: { show_usage: true, show_frequency: false } });
  const id = web.displays[0].id;
  web = setLayout(web, "desktop", [{ id, x: 2, y: 5, w: 4, h: 3 }, { id: "other", x: 0, y: 0, w: 1, h: 1 }]);
  web = setLayout(web, "tablet", [{ id, x: 1, y: 2, w: 3, h: 3 }]);
  return { web, id };
}

describe("applyDisplayOptions", () => {
  it("merges the options and keeps the kind, the identifier and the page", () => {
    const { web, id } = sample();
    const next = applyDisplayOptions(web, id, { show_frequency: true }).web;
    expect(next.displays[0]).toMatchObject({ id, kind: "processor", page: 0 });
    expect(next.displays[0].options).toMatchObject({ show_usage: true, show_frequency: true });
  });

  it("sets the height in every layout and keeps the width and the position", () => {
    const { web, id } = sample();
    const next = applyDisplayOptions(web, id, { show_frequency: true, show_temperature: true, show_threads: true });
    expect(next.web.layouts.desktop.find((item) => item.id === id)).toEqual({ id, x: 2, y: 5, w: 4, h: 4 });
    expect(next.web.layouts.tablet.find((item) => item.id === id)).toEqual({ id, x: 1, y: 2, w: 3, h: 4 });
  });

  it("leaves the other entries alone", () => {
    const { web, id } = sample();
    const next = applyDisplayOptions(web, id, { show_frequency: true, show_temperature: true, show_threads: true });
    expect(next.web.layouts.desktop.find((item) => item.id === "other")).toEqual({ id: "other", x: 0, y: 0, w: 1, h: 1 });
  });

  it("shrinks a card when a line is removed", () => {
    const { web, id } = sample();
    const grown = applyDisplayOptions(web, id, { show_frequency: true, show_temperature: true, show_threads: true }).web;
    const shrunk = applyDisplayOptions(grown, id, { show_frequency: false, show_temperature: false, show_threads: false }).web;
    expect(shrunk.layouts.desktop[0].h).toBe(3);
  });

  it("refuses a display that does not exist", () => {
    expect(applyDisplayOptions(emptyWeb(), "missing", {}).error).toMatch(/no longer exists/);
  });

  it("does not change the height of a kind whose size is not computed", () => {
    let web = addDisplay(emptyWeb(), { kind: "feed", options: { feed: "BBC", count: 5 } });
    const id = web.displays[0].id;
    web = setLayout(web, "desktop", [{ id, x: 0, y: 0, w: 6, h: 5 }]);
    const next = applyDisplayOptions(web, id, { count: 3 }).web;
    expect(next.layouts.desktop[0].h).toBe(5);
    expect(next.displays[0].options.count).toBe(3);
  });
});
