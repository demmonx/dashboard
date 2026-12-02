import {
  FLAG_LABELS,
  FLAG_OPTIONS,
  FORECAST_MODES,
  SORT_KEYS,
  SORT_LABELS,
  USAGE_KINDS,
  USAGE_LABELS,
  USAGE_STYLES,
  PROCESS_COUNT,
} from "../../lib/displays.js";

// The controls of one kind's options, shared by the add form and the edit panel. The values are
// the "fields" of displayFields.js; `onChange` receives only the values that changed, and the
// caller merges them. It renders its controls directly inside the form, so the form's own
// styles (labels beside their fields on a wide screen) apply to them too.
export default function OptionFields({ kind, web, fields, onChange }) {
  function setFlag(key, on) {
    onChange({ flags: { ...fields.flags, [key]: on } });
  }

  return (
    <>
      {kind === "drive" ? (
        <label>
          Drive
          <input value={fields.drive} onChange={(event) => onChange({ drive: event.target.value })} maxLength={3} />
        </label>
      ) : null}

      {kind === "feed" ? (
        <>
          <label>
            Feed
            <select value={fields.feed} onChange={(event) => onChange({ feed: event.target.value })}>
              {web.feeds.map((item) => (
                <option key={item.name} value={item.name}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            Headlines
            <input
              type="number"
              min={1}
              max={10}
              value={fields.headlines}
              onChange={(event) => onChange({ headlines: event.target.value })}
            />
          </label>
        </>
      ) : null}

      {kind === "weather" || kind === "forecast" ? (
        <label>
          Place
          <select value={fields.place} onChange={(event) => onChange({ place: event.target.value })}>
            {web.places.map((item) => (
              <option key={item.name} value={item.name}>{item.name}</option>
            ))}
          </select>
        </label>
      ) : null}

      {kind === "forecast" ? (
        <label>
          Period
          <select value={fields.mode} onChange={(event) => onChange({ mode: event.target.value })}>
            {FORECAST_MODES.map((item) => (
              <option key={item} value={item}>{item === "daily" ? "Days" : "Hours"}</option>
            ))}
          </select>
        </label>
      ) : null}

      {FLAG_OPTIONS[kind] ? (
        <fieldset className="hw-checks">
          <legend>Show</legend>
          {FLAG_OPTIONS[kind].map((key) => (
            <label key={key} className="hw-check">
              <input
                type="checkbox"
                checked={fields.flags[key]}
                onChange={(event) => setFlag(key, event.target.checked)}
              />
              {FLAG_LABELS[key]}
            </label>
          ))}
        </fieldset>
      ) : null}

      {USAGE_KINDS.includes(kind) && fields.flags.show_usage ? (
        <label>
          Usage shown as
          <select value={fields.usage_style} onChange={(event) => onChange({ usage_style: event.target.value })}>
            {USAGE_STYLES.map((item) => (
              <option key={item} value={item}>{USAGE_LABELS[item]}</option>
            ))}
          </select>
        </label>
      ) : null}

      {kind === "processes" ? (
        <>
          <label>
            Sort by
            <select value={fields.sort_by} onChange={(event) => onChange({ sort_by: event.target.value })}>
              {SORT_KEYS.map((item) => (
                <option key={item} value={item}>{SORT_LABELS[item]}</option>
              ))}
            </select>
          </label>
          <label>
            Processes shown
            <input
              type="number"
              min={PROCESS_COUNT.min}
              max={PROCESS_COUNT.max}
              value={fields.processes}
              onChange={(event) => onChange({ processes: event.target.value })}
            />
          </label>
        </>
      ) : null}
    </>
  );
}
