import { useState } from "react";

// Whether the layout of this device is locked. It is a per-device convenience, kept in the
// browser: a locked layout cannot be moved by accident. Locked by default.
export const LOCK_KEY = "usb-dashboard.locked";

// Reads the lock from a storage (localStorage in the page). Anything but an explicit
// "false" means locked, and a storage that throws (private windows) means locked.
export function readLocked(storage) {
  try {
    return storage.getItem(LOCK_KEY) !== "false";
  } catch {
    return true;
  }
}

// Writes the lock. A storage that throws is ignored: the lock then lasts for the session only.
export function writeLocked(storage, locked) {
  try {
    storage.setItem(LOCK_KEY, locked ? "true" : "false");
  } catch {
    // Nothing to do: the page keeps its state in memory.
  }
}

// The browser's storage, or a stand-in that remembers nothing when the browser refuses it.
function safeStorage() {
  try {
    return window.localStorage;
  } catch {
    return { getItem: () => null, setItem: () => {} };
  }
}

// The lock state of the dashboard, and a function that changes it.
export function useLock() {
  const [locked, setLocked] = useState(() => readLocked(safeStorage()));
  function setLock(next) {
    writeLocked(safeStorage(), next);
    setLocked(next);
  }
  return [locked, setLock];
}
