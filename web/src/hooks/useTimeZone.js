import { useEffect, useState } from "react";
import { readTimeZone, TIMEZONE_KEY } from "../lib/timezone.js";

// The chosen zone, updated at once when it is changed in Settings: the change is announced by
// a window event, since the clock and the Settings view are separate components.
export const TIMEZONE_EVENT = "usb-dashboard:timezone";

function safeStorage() {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

export function useTimeZone() {
  const [zone, setZone] = useState(() => readTimeZone(safeStorage()));
  useEffect(() => {
    const update = () => setZone(readTimeZone(safeStorage()));
    window.addEventListener(TIMEZONE_EVENT, update);
    // Another page of the same browser may change it too.
    window.addEventListener("storage", (event) => {
      if (event.key === TIMEZONE_KEY) update();
    });
    return () => window.removeEventListener(TIMEZONE_EVENT, update);
  }, []);
  return zone;
}

// Announces a change of the zone to the clocks of this page.
export function announceTimeZone() {
  window.dispatchEvent(new Event(TIMEZONE_EVENT));
}
