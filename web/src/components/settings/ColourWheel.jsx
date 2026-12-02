import { useEffect, useRef, useState } from "react";
import { hslToHex, hueAt, NEUTRALS } from "../../lib/configuration.js";

// The brightness and the strength of every hue the ring offers: fixed, so that a click on the
// ring is the only choice made there. The whites, greys and blacks have their own row below it.
const SATURATION = 75;
const LIGHTNESS = 55;

// The rainbow of the ring: one conic gradient, so that every point of the ring shows the
// colour a click there would pick.
const RAINBOW = "conic-gradient(from 0deg, hsl(0 75% 55%), hsl(60 75% 55%), hsl(120 75% 55%), "
  + "hsl(180 75% 55%), hsl(240 75% 55%), hsl(300 75% 55%), hsl(360 75% 55%))";

// A colour chosen in one click: the swatch opens a panel with a circular ring of hues and a row
// of whites, greys and blacks. A click on the ring or on the row picks the colour and closes it.
export default function ColourWheel({ label, value, disabled, onPick }) {
  const [open, setOpen] = useState(false);
  const root = useRef(null);

  // A click anywhere else closes the panel, as the Options menu does.
  useEffect(() => {
    if (!open) return undefined;
    function onPointer(event) {
      if (root.current && !root.current.contains(event.target)) setOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, [open]);

  function choose(colour) {
    onPick(colour);
    setOpen(false);
  }

  // The point clicked on the ring, relative to its centre, gives the hue.
  function pickHue(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - (box.left + box.width / 2);
    const y = event.clientY - (box.top + box.height / 2);
    choose(hslToHex(hueAt(x, y), SATURATION, LIGHTNESS));
  }

  return (
    <div className="colour-wheel" ref={root}>
      <button
        type="button"
        className="colour-swatch"
        aria-label={`${label} colour`}
        aria-expanded={open}
        disabled={disabled}
        style={{ background: value }}
        onClick={() => setOpen((current) => !current)}
      />
      {open ? (
        <div className="colour-panel" role="dialog" aria-label={`${label} colours`}>
          <div className="colour-ring" style={{ backgroundImage: RAINBOW }} onClick={pickHue}>
            {/* The centre shows the colour now in use; it does not take the clicks. */}
            <span className="colour-hole" style={{ background: value }} aria-hidden="true" />
          </div>
          <div className="colour-neutrals" role="group" aria-label="Whites, greys and blacks">
            {NEUTRALS.map((grey) => (
              <button
                key={grey}
                type="button"
                className="colour-neutral"
                aria-label={grey}
                title={grey}
                style={{ background: grey }}
                onClick={() => choose(grey)}
              />
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
