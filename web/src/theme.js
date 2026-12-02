// The look of the browser, derived from the configuration document: the colours (shared
// with the USB screen, written in the document's "colors") become CSS variables. The
// function is pure: App.jsx applies its answer to the page.

// The colour names of the palette, in the order the USB screen lists them. Only these
// names become variables; any other key of the document is ignored.
export const COLOUR_NAMES = [
  "bg", "card", "line", "text", "muted", "accent", "cyan", "success", "warning", "error",
];

// A colour the browser can use: exactly #rrggbb. Anything else is dropped, so that a bad
// value never reaches the page as an invalid style.
const HEX_COLOUR = /^#[0-9a-f]{6}$/i;

// The CSS variables of the colours: "--bg" and so on, for each known name whose value is a
// valid colour. Missing or invalid names are left out, so the stylesheet's own value applies.
export function paletteVars(colors) {
  const vars = {};
  if (!colors || typeof colors !== "object") return vars;
  for (const name of COLOUR_NAMES) {
    const value = colors[name];
    if (typeof value === "string" && HEX_COLOUR.test(value)) vars[`--${name}`] = value;
  }
  return vars;
}
