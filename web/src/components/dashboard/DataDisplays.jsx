import { api } from "../../lib/api.js";
import { usePolling } from "../../hooks/usePolling.js";
import { formatDegrees, formatPercent } from "../../lib/format.js";
import { KIND_ICONS, UI } from "../../lib/icons.js";
import { nextDays, nextHours } from "../../lib/metrics.js";
import { Card, Notice } from "../common/Card.jsx";

// The places and feeds the configuration names, looked up by name.
function findByName(list, name) {
  return (list || []).find((item) => item.name === name) || null;
}

// A news feed: its headlines, refreshed every minute (the API keeps the feed for five).
export function FeedDisplay({ display, feeds }) {
  const feed = findByName(feeds, display.options.feed);
  const { data, error } = usePolling(() => api.feed(feed.url), 60, [feed?.url]);
  if (!feed) {
    return (
      <Card icon={KIND_ICONS.feed} title="News feed">
        <Notice icon={UI.problem}>This feed is not configured any more.</Notice>
      </Card>
    );
  }
  const count = Number(display.options.count) || 5;
  return (
    <Card icon={KIND_ICONS.feed} title={feed.name}>
      {data ? (
        <ol className="headlines">
          {data.headlines.slice(0, count).map((headline, index) => (
            <li key={`${index}-${headline}`}>{headline}</li>
          ))}
        </ol>
      ) : (
        <Notice icon={error ? UI.problem : UI.refresh}>
          {error ? "The feed cannot be read right now." : "Loading the headlines…"}
        </Notice>
      )}
    </Card>
  );
}

// The current weather of a place, every ten minutes.
export function WeatherDisplay({ display, places }) {
  const place = findByName(places, display.options.place);
  const { data, error } = usePolling(() => api.weather(place), 600, [place?.name]);
  if (!place) {
    return (
      <Card icon={KIND_ICONS.weather} title="Weather">
        <Notice icon={UI.problem}>This place is not configured any more.</Notice>
      </Card>
    );
  }
  return (
    <Card icon={KIND_ICONS.weather} title={place.name} subtitle={data?.label}>
      {data ? (
        <div className="figure">
          <div className="big">{formatDegrees(data.temperature)}</div>
          <p className="caption detail">
            <span><UI.humidity size={14} aria-hidden="true" /> {formatPercent(data.humidity)}</span>
            <span><UI.wind size={14} aria-hidden="true" /> {data.wind == null ? "—" : `${Math.round(data.wind)} km/h`}</span>
          </p>
        </div>
      ) : (
        <Notice icon={error ? UI.problem : UI.refresh}>
          {error ? "The weather cannot be read right now." : "Loading the weather…"}
        </Notice>
      )}
    </Card>
  );
}

// The next hours (every three) or the next days of a place.
export function ForecastDisplay({ display, places }) {
  const place = findByName(places, display.options.place);
  const mode = display.options.mode || "hourly";
  const { data, error } = usePolling(() => api.forecast(place, mode), 600, [place?.name, mode]);
  if (!place) {
    return (
      <Card icon={KIND_ICONS.forecast} title="Forecast">
        <Notice icon={UI.problem}>This place is not configured any more.</Notice>
      </Card>
    );
  }
  const title = mode === "daily" ? `${place.name} · days` : `${place.name} · hours`;
  if (!data) {
    return (
      <Card icon={KIND_ICONS.forecast} title={title}>
        <Notice icon={error ? UI.problem : UI.refresh}>
          {error ? "The forecast cannot be read right now." : "Loading the forecast…"}
        </Notice>
      </Card>
    );
  }
  const columns = mode === "daily"
    ? nextDays(data, 6).map((day) => ({ key: day.day, label: day.day.slice(5), high: day.high, low: day.low, rain: day.rain }))
    : nextHours(data, Date.now(), 6).map((hour) => ({ key: hour.time, label: hour.time, high: hour.temperature, low: null, rain: hour.rain }));
  return (
    <Card icon={KIND_ICONS.forecast} title={title}>
      <div className="forecast">
        {columns.map((column) => (
          <div className="forecast-col" key={column.key}>
            <span className="forecast-time">{column.label}</span>
            <strong>{formatDegrees(column.high)}</strong>
            {column.low != null ? <span className="muted">{formatDegrees(column.low)}</span> : null}
            <span className="rain"><UI.humidity size={12} aria-hidden="true" />{formatPercent(column.rain)}</span>
          </div>
        ))}
      </div>
    </Card>
  );
}
