// Reading the figures a display needs out of the API's snapshot (GET /metrics), and
// out of the forecast answers. Pure functions: a missing piece gives null, never a crash.

// The figure a metric shows as a percentage (or null when the snapshot has none).
export function valueOf(source, snapshot) {
  if (!snapshot) return null;
  if (source === "cpu") return snapshot.cpu?.usage ?? null;
  if (source === "gpu") return snapshot.gpu?.usage ?? null;
  if (source === "ram") return snapshot.ram?.percent ?? null;
  return null;
}

// The rates of a source, as labelled values, for the rates display.
export function ratesOf(source, snapshot) {
  if (source === "network") {
    return [
      { label: "Download", value: snapshot?.network?.down ?? null },
      { label: "Upload", value: snapshot?.network?.up ?? null },
    ];
  }
  if (source === "disk_io") {
    return [
      { label: "Read", value: snapshot?.disk_io?.read ?? null },
      { label: "Write", value: snapshot?.disk_io?.write ?? null },
    ];
  }
  return [];
}

// The hours of an hourly forecast from the current hour on, every `step` hours, at most
// `count` of them. The answer's times are local to the place, so "now" is computed with
// the offset the answer gives, not with the browser's own time zone.
export function nextHours(answer, nowMs, count, step = 3) {
  const hourly = answer?.hourly;
  if (!hourly || !Array.isArray(hourly.time)) return [];
  const offsetMs = (answer.utc_offset_seconds ?? 0) * 1000;
  const localNow = new Date(nowMs + offsetMs).toISOString().slice(0, 13); // "YYYY-MM-DDTHH"
  const start = hourly.time.findIndex((time) => time.slice(0, 13) >= localNow);
  if (start < 0) return [];
  const columns = [];
  for (let index = start; index < hourly.time.length && columns.length < count; index += step) {
    columns.push({
      time: hourly.time[index].slice(11, 16),
      temperature: hourly.temperature_2m?.[index] ?? null,
      rain: hourly.precipitation_probability?.[index] ?? null,
    });
  }
  return columns;
}

// The days of a daily forecast, at most `count` of them.
export function nextDays(answer, count) {
  const daily = answer?.daily;
  if (!daily || !Array.isArray(daily.time)) return [];
  return daily.time.slice(0, count).map((day, index) => ({
    day,
    high: daily.temperature_2m_max?.[index] ?? null,
    low: daily.temperature_2m_min?.[index] ?? null,
    rain: daily.precipitation_probability_max?.[index] ?? null,
  }));
}
