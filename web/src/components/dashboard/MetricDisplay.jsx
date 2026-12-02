import { api } from "../../lib/api.js";
import { usePolling } from "../../hooks/usePolling.js";
import { clamp, formatPercent, formatRate } from "../../lib/format.js";
import { ratesOf, valueOf } from "../../lib/metrics.js";
import { SOURCE_LABELS, STYLE_LABELS } from "../../lib/displays.js";
import { SOURCE_ICONS, UI } from "../../lib/icons.js";
import { Card } from "../common/Card.jsx";
import UsageView from "./UsageView.jsx";

// Rates (download and upload, read and write): one line each, with its label.
export function RatesView({ source, snapshot }) {
  return (
    <dl className="rates">
      {ratesOf(source, snapshot).map((rate) => (
        <div key={rate.label}>
          <dt>
            <span className="rate-icon" aria-hidden="true">
              {rate.label === "Download" || rate.label === "Read" ? <UI.down size={13} /> : <UI.up size={13} />}
            </span>
            {rate.label}
          </dt>
          <dd>{formatRate(rate.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

// A drive: the space used (asked to the API) and the disks' rates from the snapshot.
export function DriveView({ drive, snapshot }) {
  const { data, error } = usePolling(() => api.disk(drive), 5, [drive]);
  const percent = data?.percent ?? null;
  return (
    <div className="figure">
      <div className="big small">{percent == null ? "—" : `${formatPercent(percent)} used`}</div>
      <div
        className="bar"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent ?? undefined}
        aria-label={`drive ${drive} used`}
      >
        <div
          className={percent != null && percent >= 90 ? "bar-fill danger" : "bar-fill"}
          style={{ width: `${clamp(percent ?? 0, 0, 100)}%` }}
        />
      </div>
      <p className="caption">
        {drive} {error && data == null ? "unavailable" : ""}
        {" · read "}
        {formatRate(snapshot?.disk_io?.read ?? null)}
        {" · write "}
        {formatRate(snapshot?.disk_io?.write ?? null)}
      </p>
    </div>
  );
}

// The metric display: what the card shows for a source, in the style the user chose. The
// percentage styles (bar, percentage, half gauge, graph) are drawn by UsageView, which the
// hardware cards share.
export default function MetricDisplay({ display, snapshot }) {
  const { source, style } = display;
  let body;
  if (style === "disk") {
    body = <DriveView drive={display.options.drive} snapshot={snapshot} />;
  } else if (style === "rates") {
    body = <RatesView source={source} snapshot={snapshot} />;
  } else {
    body = <UsageView style={style} value={valueOf(source, snapshot)} metric={source} />;
  }
  return (
    <Card icon={SOURCE_ICONS[source]} title={SOURCE_LABELS[source]} subtitle={style === "disk" ? display.options.drive : STYLE_LABELS[style]}>
      {body}
    </Card>
  );
}
