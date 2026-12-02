import { useEffect, useState } from "react";
import { Cpu, ListOrdered, Monitor, Network, Volume2 } from "lucide-react";
import { api } from "../../lib/api.js";
import { usePolling } from "../../hooks/usePolling.js";
import { titleOf } from "../../lib/displays.js";
import {
  audioRows,
  driveLines,
  graphicsLines,
  hasLines,
  memoryLines,
  networkAddress,
  networkRates,
  processRows,
  processorLines,
  usageViewOf,
} from "../../lib/hardware.js";
import { SOURCE_ICONS, UI } from "../../lib/icons.js";
import { Card, Notice } from "../common/Card.jsx";
import UsageView from "./UsageView.jsx";
import "../../styles/hardware.css";

// The card shown while the first snapshot is still on its way.
function Waiting({ icon, display }) {
  return (
    <Card icon={icon} title={titleOf(display)}>
      <Notice icon={UI.refresh}>Loading the figures…</Notice>
    </Card>
  );
}

// Labelled lines (label and figure), one per enabled option.
function Lines({ lines }) {
  return (
    <dl className="hw-lines">
      {lines.map((line) => (
        <div className="hw-line" key={line.label}>
          <dt>{line.label}</dt>
          <dd>{line.text}</dd>
        </div>
      ))}
    </dl>
  );
}

// The body of a figure card. The usage line (when its option is on) is drawn in the style
// the user chose (`view`, from usageViewOf): a bar, a percentage, a half gauge or a graph.
// The other lines follow as text. No line at all gives a notice.
function Figures({ lines, view }) {
  if (lines.length === 0) return <Notice>No line is shown.</Notice>;
  const usage = lines.find((line) => line.usage);
  const rest = lines.filter((line) => !line.usage);
  return (
    <>
      {usage ? <UsageView style={view.style} value={usage.percent} metric={view.metric} /> : null}
      {rest.length ? <Lines lines={rest} /> : null}
    </>
  );
}

// The RAM speed is static, so it is asked to the API once for the whole page: every memory
// card shares the same request. A failed request is forgotten, so a later card asks again.
let ramSpeedRequest = null;
function requestRamSpeed() {
  if (!ramSpeedRequest) {
    ramSpeedRequest = api.system()
      .then((facts) => facts?.ram_speed ?? null)
      .catch(() => {
        ramSpeedRequest = null;
        return null;
      });
  }
  return ramSpeedRequest;
}

// The RAM speed in MT/s, or null while it is unknown. Hooks run before any early return.
function useRamSpeed() {
  const [speed, setSpeed] = useState(null);
  useEffect(() => {
    let alive = true;
    requestRamSpeed().then((value) => {
      if (alive) setSpeed(value);
    });
    return () => {
      alive = false;
    };
  }, []);
  return speed;
}

// The processor: the usage in its chosen style (when on), then the enabled lines.
export function ProcessorDisplay({ display, snapshot }) {
  if (!snapshot) return <Waiting icon={Cpu} display={display} />;
  const lines = processorLines(display.options, snapshot.cpu);
  return (
    <Card icon={Cpu} title={titleOf(display)}>
      <div className="hw-body">
        <Figures lines={lines} view={usageViewOf("processor", display.options)} />
      </div>
    </Card>
  );
}

// The graphics card: the usage in its chosen style (when on), then the enabled lines.
export function GraphicsDisplay({ display, snapshot }) {
  if (!snapshot) return <Waiting icon={Monitor} display={display} />;
  const lines = graphicsLines(display.options, snapshot.gpu);
  return (
    <Card icon={Monitor} title={titleOf(display)}>
      <div className="hw-body">
        <Figures lines={lines} view={usageViewOf("graphics", display.options)} />
      </div>
    </Card>
  );
}

// The memory: the percentage in use in its chosen style and the used and total amounts, as
// the snapshot gives them (in bytes, shown in gibibytes).
export function MemoryDisplay({ display, snapshot }) {
  const speed = useRamSpeed();
  if (!snapshot) return <Waiting icon={SOURCE_ICONS.ram} display={display} />;
  const lines = memoryLines(display.options, snapshot.ram, speed);
  return (
    <Card icon={SOURCE_ICONS.ram} title={titleOf(display)}>
      <div className="hw-body">
        <Figures lines={lines} view={usageViewOf("memory", display.options)} />
      </div>
    </Card>
  );
}

// A drive: the percentage used (asked to the API, like the metric's drive view) and the
// read and write rates of the disks from the snapshot. Hooks run before the early return.
// A graph is not offered for the drive (no usage history): usageViewOf gives it the bar.
export function DriveDisplay({ display, snapshot }) {
  const drive = display.options?.drive || "C:";
  const { data } = usePolling(() => api.disk(drive), 5, [drive]);
  if (!snapshot) return <Waiting icon={SOURCE_ICONS.disk} display={display} />;
  const lines = driveLines(display.options, data?.percent ?? null, snapshot.disk_io);
  return (
    <Card icon={SOURCE_ICONS.disk} title={titleOf(display)} subtitle={drive}>
      <div className="hw-body">
        <Figures lines={lines} view={usageViewOf("drive", display.options)} />
      </div>
    </Card>
  );
}

// The network: the download and upload rates with their arrows, and this computer's local
// address under the title (both switchable). Switching both off leaves a notice.
export function NetworkDisplay({ display, snapshot }) {
  if (!snapshot) return <Waiting icon={Network} display={display} />;
  const address = networkAddress(display.options, snapshot.network);
  const rates = networkRates(display.options, snapshot.network);
  return (
    <Card icon={Network} title={titleOf(display)} subtitle={address ?? undefined}>
      {rates.length ? (
        <dl className="rates">
          {rates.map((rate) => (
            <div key={rate.label}>
              <dt>
                <span className="rate-icon" aria-hidden="true">
                  {rate.down ? <UI.down size={13} /> : <UI.up size={13} />}
                </span>
                {rate.label}
              </dt>
              <dd>{rate.text}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <Notice>No line is shown.</Notice>
      )}
    </Card>
  );
}

// The default output and input: a line per enabled device, with its volume or "Muted".
export function AudioDisplay({ display, snapshot }) {
  if (!snapshot) return <Waiting icon={Volume2} display={display} />;
  if (!hasLines("audio", display.options)) {
    return (
      <Card icon={Volume2} title={titleOf(display)}>
        <Notice>No line is shown.</Notice>
      </Card>
    );
  }
  const rows = audioRows(display.options, snapshot.audio);
  return (
    <Card icon={Volume2} title={titleOf(display)}>
      <ul className="hw-audio">
        {rows.map((row) => (
          <li key={row.kind}>
            <span className="hw-kind">{row.label}</span>
            <span className="hw-name" title={row.name}>{row.name}</span>
            <span className="hw-value">{row.text}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// The top processes, numbered, with their processor load or memory use.
export function ProcessesDisplay({ display, snapshot }) {
  if (!snapshot) return <Waiting icon={ListOrdered} display={display} />;
  const rows = processRows(display.options, snapshot.processes);
  return (
    <Card icon={ListOrdered} title={titleOf(display)}>
      {rows.length ? (
        <ol className="hw-processes">
          {rows.map((row, index) => (
            <li key={`${index}-${row.name}`}>
              <span className="hw-rank">{index + 1}</span>
              <span className="hw-name" title={row.name}>{row.name}</span>
              <span className="hw-value">{row.text}</span>
            </li>
          ))}
        </ol>
      ) : (
        <Notice>No process yet.</Notice>
      )}
    </Card>
  );
}
