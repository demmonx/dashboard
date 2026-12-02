import { useEffect, useState } from "react";
import { formatClock, formatDate } from "../../lib/clock.js";
import { useTimeZone } from "../../hooks/useTimeZone.js";

// The time and the date, shown in the header and refreshed every second, in the zone chosen for
// this device (its own zone by default). The timer is stopped when the clock leaves the page.
export default function Clock() {
  const [now, setNow] = useState(() => new Date());
  const zone = useTimeZone();

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const text = formatClock(now, zone || undefined);
  const day = formatDate(now, zone || undefined);
  // The texts are valid time values, so the machine-readable forms are the same strings.
  return (
    <div className="clock-block">
      <time className="clock" dateTime={text}>{text}</time>
      <time className="clock-date" dateTime={day}>{day}</time>
    </div>
  );
}
