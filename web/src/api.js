// The browser's client of the API. Every call returns the JSON answer or throws an
// ApiError with the HTTP status and the message the server gave. The session of a paired
// device travels by itself, in an HttpOnly cookie: this file never sees it.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

// One request. Query parameters with no value (undefined, null, "") are left out.
export async function request(path, { method = "GET", body, query } = {}) {
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(query || {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, value);
  }
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(url, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    credentials: "same-origin",
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(response.status, data.error || response.statusText || "request failed");
  }
  return data;
}

// The calls the interface makes, one per endpoint of the API (see metrics_api.py).
export const api = {
  status: () => request("/auth/status"),
  requestPairing: (label) => request("/auth/request", { method: "POST", body: { label } }),
  pair: (code, label) => request("/auth/pair", { method: "POST", body: { code, label } }),
  sessions: () => request("/auth/sessions"),
  revokeSession: (id) => request("/auth/sessions/revoke", { method: "POST", body: { id } }),
  // The service's identity (its PC name). It needs no pairing.
  health: () => request("/health"),
  settings: () => request("/settings"),
  // What the USB screen editor offers: its widget kinds, options, palette and shortcuts.
  usbCatalog: () => request("/usb/catalog"),
  saveSettings: (document) => request("/settings", { method: "PUT", body: document }),
  // The facts that do not change (the RAM speed, the CPU name), asked once by the cards.
  system: () => request("/system"),
  metrics: () => request("/metrics"),
  history: (metric, seconds) => request("/history", { query: { metric, seconds } }),
  disk: (drive) => request("/disk", { query: { drive } }),
  feed: (url) => request("/feeds", { query: { url } }),
  weather: (place) => request("/weather", { query: placeQuery(place) }),
  forecast: (place, kind) => request("/forecast", { query: { kind, ...placeQuery(place) } }),
};

// A place is a city name, or a pair of coordinates (see web_settings.py).
export function placeQuery(place) {
  if (place.city) return { city: place.city };
  return { latitude: place.latitude, longitude: place.longitude };
}

// A short name for the device being paired, from its browser's identification: it is
// shown on the computer, next to the session, so that the user knows what to revoke.
export function deviceLabel(userAgent = "") {
  if (/iPad|Tablet/i.test(userAgent)) return "tablet";
  if (/iPhone|Android.*Mobile|Mobile/i.test(userAgent)) return "phone";
  return "browser";
}
