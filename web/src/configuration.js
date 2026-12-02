// The logic of the Configuration view: the colours shared with the USB screen. Every function returns a new document (or an error message) and never changes its
// arguments. The server checks the document again when it is saved (config.py and
// web_settings.py); these checks only give the user an immediate, readable message.

// A colour as the browser's colour input and the server's #rrggbb rule both accept it.
const HEX_COLOUR = /^#[0-9a-f]{6}$/i;

// The message for a colour that is not written #rrggbb, or null when it is.
export function colorError(value) {
  return HEX_COLOUR.test(String(value ?? "")) ? null : `"${value}" is not a colour written as #rrggbb`;
}

// The colour as the native colour input shows it: lowercase #rrggbb, with #rgb expanded.
// Anything else (a colour name written in a file, say) shows the fallback, so that the
// input always holds a valid value. The stored text is not rewritten by this.
export function swatchOf(value, fallback) {
  const text = String(value ?? "").trim();
  if (HEX_COLOUR.test(text)) return text.toLowerCase();
  const short = /^#([0-9a-f])([0-9a-f])([0-9a-f])$/i.exec(text);
  if (short) return `#${short[1]}${short[1]}${short[2]}${short[2]}${short[3]}${short[3]}`.toLowerCase();
  return fallback;
}

// Sets one colour, stored in lowercase as the server saves it. An invalid value is refused.
export function setColor(document, name, value) {
  const error = colorError(value);
  if (error) return { error };
  return { document: { ...document, colors: { ...(document.colors || {}), [name]: String(value).toLowerCase() } } };
}

// Puts every colour back to the palette default of the catalog (GET /usb/catalog). The rest
// of the document is kept as it is.
export function resetColours(document, catalog) {
  const colors = Object.fromEntries((catalog.palette || []).map((entry) => [entry.name, entry.default]));
  return { document: { ...document, colors } };
}

// Every colour problem of a document: a colour that is not #rrggbb, named for its label.
// An empty list means every palette colour is valid.
export function colourErrors(document, catalog) {
  const errors = [];
  for (const entry of catalog.palette || []) {
    const value = (document.colors || {})[entry.name];
    if (value === undefined) continue; // the server always sends every colour
    const error = colorError(value);
    if (error) errors.push(`colour "${entry.label}": ${error}`);
  }
  return errors;
}

// Converts a hue (0 to 360 degrees), a saturation and a lightness (0 to 100) to "#rrggbb".
// Used only to lay out the colour ring, so the colours are evenly spread around the hue circle.
export function hslToHex(hue, saturation, lightness) {
  const s = saturation / 100;
  const l = lightness / 100;
  const a = s * Math.min(l, 1 - l);
  const channel = (n) => {
    const k = (n + hue / 30) % 12;
    const value = l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1));
    return Math.round(value * 255).toString(16).padStart(2, "0");
  };
  return `#${channel(0)}${channel(8)}${channel(4)}`;
}

// The colours of the ring, one click each: evenly spread around the hue circle, all at the
// same brightness, so that nothing has to be chosen but the colour itself.
export function wheelColours(count = 12) {
  return Array.from({ length: count }, (_, index) => hslToHex((index * 360) / count, 75, 55));
}

export const WHEEL_COLOURS = wheelColours(12);

// The hue, in degrees, of a point of the ring: 0 at the top, then clockwise. (x, y) is the
// point's offset from the centre of the ring, with y growing downwards, as on screen.
export function hueAt(x, y) {
  const degrees = (Math.atan2(y, x) * 180) / Math.PI;
  return (degrees + 90 + 360) % 360;
}

// Whites, greys and blacks, from white to black: the neutral row of the colour picker, since
// a hue ring cannot give them.
export function greyscale(count) {
  return Array.from({ length: count }, (_, index) => {
    const level = 255 - Math.round((255 * index) / (count - 1));
    const hex = level.toString(16).padStart(2, "0");
    return `#${hex}${hex}${hex}`;
  });
}

export const NEUTRALS = greyscale(9);
