import { describe, expect, it } from "vitest";
import { UI } from "../../src/lib/icons.js";

// The page's views and buttons name their icons through UI. An unknown name is an
// undefined component, which crashes the whole page (a black screen), so each name the
// views use is checked here.
describe("the icons of the views", () => {
  it("has an icon for every view of the page", () => {
    for (const name of ["dashboard", "edit", "usb", "settings", "look"]) {
      expect(UI[name], name).toBeTypeOf("object");
    }
  });
});
