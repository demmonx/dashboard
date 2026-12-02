// What the dashboard can show: the kinds of displays, and for each kind of metric the
// shapes it can take. Pure data and functions, mirrored by web_settings.py, which is
// the one that accepts or refuses what is saved.

export const KINDS = [
  "metric",
  "feed",
  "weather",
  "forecast",
  "processor",
  "graphics",
  "memory",
  "drive",
  "network",
  "audio",
  "processes",
];

export const KIND_LABELS = {
  metric: "Metric",
  feed: "News feed",
  weather: "Current weather",
  forecast: "Forecast",
  processor: "Processor",
  graphics: "Graphics card",
  memory: "Memory (RAM)",
  drive: "Drive",
  network: "Network",
  audio: "Audio",
  processes: "Top processes",
};

// Which shapes each metric can take (the same table as METRIC_SOURCES in web_settings.py).
export const SOURCE_STYLES = {
  cpu: ["percent", "bar", "graph", "gauge"],
  gpu: ["percent", "bar", "graph", "gauge"],
  ram: ["percent", "bar", "graph", "gauge"],
  disk: ["disk"],
  network: ["rates"],
  disk_io: ["rates"],
};

export const SOURCE_LABELS = {
  cpu: "Processor",
  gpu: "Graphics card",
  ram: "Memory",
  disk: "Drive space",
  network: "Network (download and upload)",
  disk_io: "Disks (read and write)",
};

export const STYLE_LABELS = {
  percent: "Percentage",
  bar: "Progress bar",
  graph: "Graph (last minutes)",
  disk: "Drive: space used and rates",
  rates: "Rates",
  gauge: "Half gauge",
};

export const FORECAST_MODES = ["hourly", "daily"];

// The boolean options of the hardware displays, in the order the form shows them. Each
// is on by default; an option that is off removes its line from the card.
export const FLAG_OPTIONS = {
  processor: ["show_usage", "show_frequency", "show_temperature", "show_threads"],
  graphics: ["show_usage", "show_frequency", "show_temperature", "show_fan", "show_fps"],
  memory: ["show_usage", "show_used", "show_speed"],
  drive: ["show_usage", "show_io"],
  network: ["show_rates", "show_address"],
  audio: ["show_output", "show_input"],
};

export const FLAG_LABELS = {
  show_usage: "Usage",
  show_frequency: "Frequency",
  show_temperature: "Temperature",
  show_threads: "Thread count",
  show_fan: "Fan speed",
  show_fps: "Frames per second",
  show_output: "Default output",
  show_input: "Default input",
  show_used: "Used / total",
  show_io: "Read and write",
  show_rates: "Download and upload",
  show_address: "Local address",
  show_speed: "Speed",
};

// The kinds whose usage can be shown in several styles, and the styles themselves (the
// same list as USAGE_STYLES in web_settings.py). The bar is the default, as it always was.
export const USAGE_KINDS = ["processor", "graphics", "memory", "drive"];
export const USAGE_STYLES = ["bar", "percent", "gauge", "graph"];
export const USAGE_LABELS = { bar: "Bar", percent: "Percentage", gauge: "Half gauge", graph: "Graph" };
export const DEFAULT_USAGE_STYLE = "bar";

// The style a usage is shown in: the one given when it is known, the bar otherwise.
export function usageStyleOf(style) {
  return USAGE_STYLES.includes(style) ? style : DEFAULT_USAGE_STYLE;
}

// The processes display ranks the rows by processor load or by memory use.
export const SORT_KEYS = ["cpu", "memory"];
export const SORT_LABELS = { cpu: "Processor load", memory: "Memory use" };

// How many processes the processes display may show.
export const PROCESS_COUNT = { min: 1, max: 10, fallback: 5 };

// A whole number of processes inside the allowed range; a missing one gives the default.
export function clampCount(value) {
  if (value == null || value === "") return PROCESS_COUNT.fallback;
  const count = Math.round(Number(value));
  if (!Number.isFinite(count)) return PROCESS_COUNT.fallback;
  return Math.min(PROCESS_COUNT.max, Math.max(PROCESS_COUNT.min, count));
}

// The boolean options listed in `keys`, each taken from `fields` or on by default.
function flagsOf(fields, keys) {
  return Object.fromEntries(keys.map((key) => [key, fields[key] ?? true]));
}

// A new display of a kind, with the first shape each source offers. The identifier is
// derived from the kind and what it shows, then made unique by the caller.
export function newDisplay(kind, fields = {}) {
  if (kind === "metric") {
    const source = fields.source || "cpu";
    const style = fields.style || SOURCE_STYLES[source][0];
    const options = source === "disk" ? { drive: fields.drive || "C:" } : {};
    return { id: "", kind, source, style, options };
  }
  if (kind === "feed") {
    return { id: "", kind, options: { feed: fields.feed || "", count: fields.count || 5 } };
  }
  if (kind === "weather") {
    return { id: "", kind, options: { place: fields.place || "" } };
  }
  if (kind === "forecast") {
    return { id: "", kind, options: { place: fields.place || "", mode: fields.mode || "hourly" } };
  }
  if (kind === "processor" || kind === "graphics" || kind === "audio" || kind === "memory" || kind === "network") {
    const options = flagsOf(fields, FLAG_OPTIONS[kind]);
    // Only the kinds that show a usage carry its style; audio has none.
    if (USAGE_KINDS.includes(kind)) options.usage_style = usageStyleOf(fields.usage_style);
    return { id: "", kind, options };
  }
  if (kind === "drive") {
    // The drive is a letter with its colon (like "C:"); the usage and rates are flags.
    const options = { drive: fields.drive || "C:", ...flagsOf(fields, FLAG_OPTIONS[kind]) };
    options.usage_style = usageStyleOf(fields.usage_style);
    return { id: "", kind, options };
  }
  if (kind === "processes") {
    const sortBy = SORT_KEYS.includes(fields.sort_by) ? fields.sort_by : "cpu";
    return { id: "", kind, options: { sort_by: sortBy, count: clampCount(fields.count) } };
  }
  throw new Error(`unknown kind of display: ${kind}`);
}

// A readable base for an identifier, then unique among the existing ones. Identifiers
// must match the pattern of web_settings.py: lowercase, starting with a letter.
export function uniqueId(display, existingIds) {
  const base = [display.kind, display.source, display.style]
    .filter(Boolean)
    .join("_")
    .toLowerCase()
    .replace(/[^a-z0-9_-]/g, "");
  const start = /^[a-z]/.test(base) ? base : `d${base}`;
  let candidate = start.slice(0, 36);
  let counter = 2;
  while (existingIds.has(candidate)) {
    candidate = `${start.slice(0, 30)}_${counter}`;
    counter += 1;
  }
  return candidate;
}

// The title shown on a display's card.
export function titleOf(display) {
  if (display.kind === "metric") return SOURCE_LABELS[display.source];
  return KIND_LABELS[display.kind];
}
