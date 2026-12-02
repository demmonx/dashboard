// The controls of a display's options, as one set of values (the "fields"). The add form and
// the edit panel both use these functions, so that a control and its checks exist once. Pure
// functions, tested in tests/displayFields.test.js.

import {
  DEFAULT_USAGE_STYLE,
  FLAG_OPTIONS,
  PROCESS_COUNT,
  SORT_KEYS,
  clampCount,
  newDisplay,
  usageStyleOf,
} from "./displays.js";

// The kinds whose options can be changed after they are added. The plain metric has no option
// in the form, so it has no edit button.
const OTHER_EDITABLE = ["feed", "weather", "forecast", "processes"];

// Whether a display of this kind has options to edit.
export function isEditable(kind) {
  return OTHER_EDITABLE.includes(kind) || Boolean(FLAG_OPTIONS[kind]);
}

// The values the form starts with: the defaults of a new display of any kind.
export function blankFields() {
  return {
    drive: "C:",
    feed: "",
    place: "",
    mode: "hourly",
    headlines: 5,
    flags: Object.fromEntries(Object.values(FLAG_OPTIONS).flat().map((key) => [key, true])),
    usage_style: DEFAULT_USAGE_STYLE,
    sort_by: "cpu",
    processes: PROCESS_COUNT.fallback,
  };
}

// The values of an existing display, read from its options. An option that is missing takes the
// default of the form, so that the panel always shows a valid choice.
export function fieldsOf(kind, options = {}) {
  const base = blankFields();
  const flags = { ...base.flags };
  for (const key of FLAG_OPTIONS[kind] || []) flags[key] = options[key] ?? true;
  return {
    ...base,
    drive: options.drive ?? base.drive,
    feed: options.feed ?? base.feed,
    place: options.place ?? base.place,
    mode: options.mode ?? base.mode,
    headlines: kind === "feed" && options.count != null ? options.count : base.headlines,
    flags,
    usage_style: usageStyleOf(options.usage_style),
    sort_by: SORT_KEYS.includes(options.sort_by) ? options.sort_by : base.sort_by,
    processes: kind === "processes" ? clampCount(options.count) : base.processes,
  };
}

// The arguments newDisplay takes for a kind, from the values of the form. The count is the
// processes count for the processes display and the headlines count for a feed.
export function displayArgs(kind, fields) {
  return {
    drive: fields.drive,
    feed: fields.feed,
    place: fields.place,
    mode: fields.mode,
    ...fields.flags,
    usage_style: fields.usage_style,
    sort_by: fields.sort_by,
    count: kind === "processes" ? Number(fields.processes) : Number(fields.headlines),
  };
}

// A new display of a kind, built from the values of the form (the caller gives it a page and an id).
export function displayFrom(kind, fields) {
  return newDisplay(kind, displayArgs(kind, fields));
}

// The options of a display of a kind, built from the values of the form.
export function optionsFrom(kind, fields) {
  return displayFrom(kind, fields).options;
}

// The message for the first value the form refuses, or an empty string when all are valid. The
// same checks run for an added display and for an edited one.
export function optionProblem(kind, fields) {
  if (kind === "drive" && !fields.drive.trim()) return "Give a drive, such as C:.";
  if (kind === "feed" && !fields.feed) return "Add a feed in Settings first.";
  if ((kind === "weather" || kind === "forecast") && !fields.place) return "Add a place in Settings first.";
  if (kind === "processes") {
    const wanted = Number(fields.processes);
    if (!Number.isInteger(wanted) || wanted < PROCESS_COUNT.min || wanted > PROCESS_COUNT.max) {
      return `Show from ${PROCESS_COUNT.min} to ${PROCESS_COUNT.max} processes.`;
    }
  }
  return "";
}
