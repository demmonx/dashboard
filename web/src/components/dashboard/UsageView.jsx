import { useEffect, useRef } from "react";
import uPlot from "uplot";
import { api } from "../../lib/api.js";
import { usePolling } from "../../hooks/usePolling.js";
import { ageLabel, clamp, formatPercent } from "../../lib/format.js";
import { ARC_LENGTH, ARC_PATH, GAUGE_VIEW_BOX, fillOffset, gaugeValue } from "../../lib/gauge.js";
import { Notice } from "../common/Card.jsx";
import "../../styles/gauge.css";

// The sampling period of the API's history: one value every two seconds.
const SAMPLE_SECONDS = 2;
const WINDOW_SECONDS = 600;

// The number a display shows as text, with a bar under it when it is a percentage.
export function PercentView({ value, bar }) {
  return (
    <div className="figure">
      <div className="big">{formatPercent(value)}</div>
      {bar ? (
        <div
          className="bar"
          role="meter"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={value ?? undefined}
          aria-label="usage"
        >
          <div className="bar-fill" style={{ width: `${clamp(value ?? 0, 0, 100)}%` }} />
        </div>
      ) : null}
    </div>
  );
}

// A half-circle gauge: the arc fills from left to right with the percentage and the
// number sits under its centre. It is an SVG scaled to the card, so it needs no size.
export function GaugeView({ value }) {
  const shown = gaugeValue(value);
  return (
    <div
      className="gauge"
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={shown ?? undefined}
      aria-label="usage"
    >
      <svg viewBox={GAUGE_VIEW_BOX} aria-hidden="true">
        <path className="gauge-track" d={ARC_PATH} pathLength={ARC_LENGTH} />
        <path
          className="gauge-fill"
          d={ARC_PATH}
          pathLength={ARC_LENGTH}
          strokeDasharray={ARC_LENGTH}
          strokeDashoffset={fillOffset(value)}
        />
        <text className="gauge-value" x="100" y="92" textAnchor="middle">
          {formatPercent(value)}
        </text>
      </svg>
    </div>
  );
}

// The last minutes of a figure, as a curve (uPlot). The history is asked from the API;
// the curve is drawn once the data arrives and follows the size of its card.
export function GraphView({ source }) {
  const { data, error } = usePolling(
    () => api.history(source, WINDOW_SECONDS),
    5,
    [source],
  );
  const host = useRef(null);
  const plot = useRef(null);

  useEffect(() => {
    const element = host.current;
    if (!element) return undefined;
    const observer = new ResizeObserver(() => {
      if (plot.current) {
        plot.current.setSize({ width: element.clientWidth, height: element.clientHeight });
      }
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      plot.current?.destroy();
      plot.current = null;
    };
  }, []);

  useEffect(() => {
    const values = data?.values ?? [];
    if (values.length < 2 || !host.current) return;
    // The x axis is the time before now, in seconds: the newest value is at 0.
    const times = values.map((_, index) => (index - (values.length - 1)) * SAMPLE_SECONDS);
    const payload = [times, values];
    if (plot.current) {
      plot.current.setData(payload);
      return;
    }
    const width = host.current.clientWidth || 300;
    const height = host.current.clientHeight || 150;
    plot.current = new uPlot(
      {
        width,
        height,
        legend: { show: false },
        cursor: { show: false },
        scales: { y: { range: [0, source === "ram" || source === "cpu" || source === "gpu" ? 100 : null] } },
        axes: [
          // Ticks are seconds before now: seconds for a short window, minutes for a long one.
          { stroke: "#8fa3af", grid: { stroke: "#2c3d47" }, values: (_, ticks) => ticks.map(ageLabel) },
          { stroke: "#8fa3af", grid: { stroke: "#2c3d47" } },
        ],
        series: [{}, { stroke: "#ff6b1a", width: 2, fill: "rgba(255,107,26,0.12)" }],
      },
      payload,
      host.current,
    );
  }, [data, source]);

  return (
    <div className="graph">
      {error && data == null ? <Notice>No history yet.</Notice> : null}
      <div ref={host} className="graph-host" />
    </div>
  );
}

// A usage shown in the style the user chose: a bar, a percentage, a half gauge or a graph.
// `value` is the current percentage (the graph ignores it); `metric` names the /history
// series a graph reads. A graph without a metric falls back to the bar, so nothing blank.
export default function UsageView({ style, value, metric }) {
  if (style === "graph" && metric) return <GraphView source={metric} />;
  if (style === "percent") return <PercentView value={value} />;
  if (style === "gauge") return <GaugeView value={value} />;
  return <PercentView value={value} bar />;
}
