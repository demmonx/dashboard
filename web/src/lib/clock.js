// Pure helpers for the header: the clock's text and the title of the page. They have no
// side effects so that they can be tested without a browser.

// The clock's fields in a time zone (an IANA name such as "Europe/Paris"), or in the device's
// own zone when none is given or the name is not known to this browser.
export function zonedParts(date, timeZone) {
  if (timeZone) {
    try {
      const parts = new Intl.DateTimeFormat("en-GB", {
        timeZone,
        hourCycle: "h23",
        year: "numeric",
        month: "short",
        day: "numeric",
        weekday: "short",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }).formatToParts(date);
      const field = (type) => parts.find((part) => part.type === type)?.value ?? "";
      return {
        hours: Number(field("hour")),
        minutes: Number(field("minute")),
        seconds: Number(field("second")),
        weekday: field("weekday"),
        day: Number(field("day")),
        month: field("month"),
        year: Number(field("year")),
      };
    } catch {
      // An unknown zone name: the device's own clock is shown instead.
    }
  }
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  return {
    hours: date.getHours(),
    minutes: date.getMinutes(),
    seconds: date.getSeconds(),
    weekday: days[date.getDay()],
    day: date.getDate(),
    month: months[date.getMonth()],
    year: date.getFullYear(),
  };
}

// The time as HH:MM:SS, 24-hour, in the given zone (the device's own zone by default). The text
// is also a valid value for a <time> element.
export function formatClock(date, timeZone) {
  const { hours, minutes, seconds } = zonedParts(date, timeZone);
  const pad = (number) => String(number).padStart(2, "0");
  return `${pad(hours)}:${pad(minutes)}:${pad(seconds)}`;
}

// The date as "Wed 2 Dec 2026", in the given zone. The text is also a valid value for a <time>.
export function formatDate(date, timeZone) {
  const { weekday, day, month, year } = zonedParts(date, timeZone);
  return `${weekday} ${day} ${month} ${year}`;
}

// The zone's name for the Settings list: the device's own zone when none is chosen.
export function deviceZone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

// The title of the page: "Dashboard - <PC name>" once the name is known, "Dashboard" alone
// before that (or when the service gave no usable name).
export function pageTitle(hostname) {
  const name = typeof hostname === "string" ? hostname.trim() : "";
  return name ? `Dashboard - ${name}` : "Dashboard";
}
