// The time zone of this device's clock: a per-device choice, kept in the browser (like the
// layout lock), so that a tablet can show its own zone. Empty means the device's own zone.
export const TIMEZONE_KEY = "usb-dashboard.timezone";

// Reads the chosen zone; "" when none is chosen or the storage cannot be read (a private
// window may refuse it, and the device's own zone is then shown).
export function readTimeZone(storage) {
  try {
    return storage?.getItem(TIMEZONE_KEY) || "";
  } catch {
    return "";
  }
}

// Keeps the chosen zone; a storage that refuses the write changes nothing.
export function writeTimeZone(storage, zone) {
  try {
    if (zone) storage?.setItem(TIMEZONE_KEY, zone);
    else storage?.removeItem(TIMEZONE_KEY);
  } catch {
    // Not kept: the choice then lasts until the page is closed.
  }
}

// The zones offered in Settings: the browser's own list when it has one, else a short list.
export function zoneChoices() {
  try {
    if (typeof Intl.supportedValuesOf === "function") return Intl.supportedValuesOf("timeZone");
  } catch {
    // Older browsers: fall through to the short list.
  }
  return ["UTC", "Europe/London", "Europe/Paris", "Europe/Berlin", "America/New_York",
    "America/Los_Angeles", "Asia/Tokyo", "Australia/Sydney"];
}
