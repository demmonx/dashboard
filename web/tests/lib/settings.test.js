import { describe, expect, it } from "vitest";
import {
  addDisplay,
  addFeed,
  addPlace,
  emptyWeb,
  removeDisplay,
  removeFeed,
  removePlace,
  refreshOf,
  replaceFeedsAndPlaces,
  setLayout,
  setRefreshSeconds,
  webOf,
  withWeb,
} from "../../src/lib/settings.js";

describe("feeds", () => {
  it("adds a feed with a web address", () => {
    const result = addFeed(emptyWeb(), { name: "BBC", url: " https://feeds.example/rss " });
    expect(result.web.feeds).toEqual([{ name: "BBC", url: "https://feeds.example/rss" }]);
  });

  it("refuses an address that is not a web one", () => {
    expect(addFeed(emptyWeb(), { name: "X", url: "file:///etc/passwd" }).error).toMatch(/http/);
  });

  it("refuses a name that is already used or empty", () => {
    const { web } = addFeed(emptyWeb(), { name: "BBC", url: "https://a.example" });
    expect(addFeed(web, { name: "BBC", url: "https://b.example" }).error).toMatch(/already/);
    expect(addFeed(web, { name: "  ", url: "https://b.example" }).error).toMatch(/name/);
  });

  it("removing a feed removes the displays that show it", () => {
    let web = addFeed(emptyWeb(), { name: "BBC", url: "https://a.example" }).web;
    web = addDisplay(web, { kind: "feed", options: { feed: "BBC", count: 5 } });
    web = removeFeed(web, "BBC");
    expect(web.feeds).toEqual([]);
    expect(web.displays).toEqual([]);
  });
});

describe("places", () => {
  it("adds a place by its city name", () => {
    expect(addPlace(emptyWeb(), { name: "Lyon", city: "Lyon" }).web.places).toEqual([
      { name: "Lyon", city: "Lyon" },
    ]);
  });

  it("refuses a place without a city name", () => {
    expect(addPlace(emptyWeb(), { name: "X", city: "  " }).error).toMatch(/Give a city/);
  });

  it("removing a place removes the displays that use it", () => {
    let web = addPlace(emptyWeb(), { name: "Lyon", city: "Lyon" }).web;
    web = addDisplay(web, { kind: "weather", options: { place: "Lyon" } });
    expect(removePlace(web, "Lyon").displays).toEqual([]);
  });
});

describe("replaceFeedsAndPlaces", () => {
  it("drops the displays and positions of a feed or a place that is gone", () => {
    let web = addFeed(emptyWeb(), { name: "BBC", url: "https://a.example" }).web;
    web = addPlace(web, { name: "Lyon", city: "Lyon" }).web;
    web = addDisplay(web, { kind: "feed", options: { feed: "BBC", count: 5 } });
    web = addDisplay(web, { kind: "weather", options: { place: "Lyon" } });
    const feedId = web.displays[0].id;
    web = setLayout(web, "desktop", [{ id: feedId, x: 0, y: 0, w: 4, h: 3 }]);
    const next = replaceFeedsAndPlaces(web, [{ name: "BBC", url: "https://a.example" }], []);
    expect(next.displays.map((display) => display.kind)).toEqual(["feed"]);
    expect(next.layouts.desktop).toEqual([{ id: feedId, x: 0, y: 0, w: 4, h: 3 }]);
    expect(next.places).toEqual([]);
  });
});

describe("displays and layouts", () => {
  it("gives each new display its own identifier", () => {
    let web = addDisplay(emptyWeb(), { kind: "metric", source: "cpu", style: "bar", options: {} });
    web = addDisplay(web, { kind: "metric", source: "cpu", style: "bar", options: {} });
    expect(web.displays.map((display) => display.id)).toEqual(["metric_cpu_bar", "metric_cpu_bar_2"]);
  });

  it("removing a display removes its position on every layout", () => {
    let web = addDisplay(emptyWeb(), { kind: "metric", source: "ram", style: "bar", options: {} });
    const id = web.displays[0].id;
    web = setLayout(web, "desktop", [{ id, x: 0, y: 0, w: 4, h: 3 }]);
    web = removeDisplay(web, id);
    expect(web.layouts.desktop).toEqual([]);
  });

  it("a document without a web section gets an empty one", () => {
    expect(webOf({ pages: [] })).toEqual(emptyWeb());
  });

  it("the web section replaces only itself in the document", () => {
    const document = withWeb({ pages: [{ name: "Main" }] }, emptyWeb());
    expect(document.pages).toEqual([{ name: "Main" }]);
  });
});

describe("refresh rate", () => {
  it("defaults to 2 seconds when the section holds no usable value", () => {
    expect(refreshOf(emptyWeb())).toBe(2);
    expect(refreshOf({})).toBe(2);
    expect(refreshOf({ refresh_seconds: 0 })).toBe(2);
    expect(refreshOf({ refresh_seconds: "5" })).toBe(2);
    expect(webOf({ pages: [] }).refresh_seconds).toBe(2);
  });

  it("keeps a stored value from 1 to 60", () => {
    expect(refreshOf({ refresh_seconds: 1 })).toBe(1);
    expect(refreshOf({ refresh_seconds: 60 })).toBe(60);
  });

  it("accepts a whole number of seconds from 1 to 60, typed or not", () => {
    expect(setRefreshSeconds(emptyWeb(), "5").web.refresh_seconds).toBe(5);
    expect(setRefreshSeconds(emptyWeb(), " 60 ").web.refresh_seconds).toBe(60);
    expect(setRefreshSeconds(emptyWeb(), 1).web.refresh_seconds).toBe(1);
  });

  it("refuses a value out of range, empty or not a whole number, with a message", () => {
    for (const bad of ["0", "61", "", "  ", "2.5", "1e1", "-3", "abc", undefined]) {
      const result = setRefreshSeconds(emptyWeb(), bad);
      expect(result.web).toBeUndefined();
      expect(result.error).toMatch(/1 to 60/);
    }
  });

  it("does not change the section it was given", () => {
    const web = emptyWeb();
    setRefreshSeconds(web, "9");
    expect(web.refresh_seconds).toBe(2);
  });
});
