import { useEffect, useRef, useState } from "react";
import "../../styles/usbScreen.css";
import { colourErrors, resetColours, setColor, swatchOf } from "../../lib/configuration.js";
import ColourWheel from "./ColourWheel.jsx";

// How long the view waits after the last change before it saves. A colour picker sends many
// changes while it is moved, and only the last one should reach the server.
const SAVE_DELAY_MS = 500;

// The Configuration view: the colours of the palette. They are shared with the USB screen
// (the same palette drives both, and the USB screen reads it at daemon start, so a colour
// change needs a restart of the daemon). Each change is saved by itself, a moment after the
// last one: there is no save button. The logic is in configuration.js.
//
// Props:
// - settings: the whole document (the result of GET /settings);
// - catalog: the palette (names, labels, defaults) from GET /usb/catalog;
// - onSave(document): called with the whole document when a change is saved;
// - saving: true while a save is in progress (disables the controls).
export default function Configuration({ settings, catalog, onSave, saving }) {
  const [draft, setDraft] = useState(settings);
  const [message, setMessage] = useState({ text: "", ok: true });
  // The reset of every colour waits for a confirmation.
  const [confirmReset, setConfirmReset] = useState(false);
  // The change waiting to be saved, and the timer that saves it.
  const pending = useRef(null);
  const timer = useRef(null);
  // The latest callbacks, read by the timer, which may fire after a re-render.
  const onSaveRef = useRef(onSave);
  onSaveRef.current = onSave;
  const catalogRef = useRef(catalog);
  catalogRef.current = catalog;

  // A new document from the server replaces the draft, unless a change of this view is
  // still waiting to be saved: that one is newer, and must not be overwritten.
  useEffect(() => {
    if (pending.current === null) setDraft(settings);
  }, [settings]);

  // Saves the change waiting now: the timer calls it, and so does leaving the view.
  function flush() {
    clearTimeout(timer.current);
    timer.current = null;
    const next = pending.current;
    pending.current = null;
    if (next !== null && colourErrors(next, catalogRef.current).length === 0) {
      onSaveRef.current(next);
    }
  }

  // Leaving the view saves a change that is still waiting, instead of losing it.
  useEffect(() => () => flush(), []);

  const errors = colourErrors(draft, catalog);
  const colors = draft.colors || {};

  // Applies an operation's answer: a new document (saved a moment later), or an error shown.
  function apply(result) {
    if (result.error) {
      setMessage({ text: result.error, ok: false });
      return;
    }
    setDraft(result.document);
    setMessage({ text: "", ok: true });
    pending.current = result.document;
    clearTimeout(timer.current);
    timer.current = setTimeout(flush, SAVE_DELAY_MS);
  }

  return (
    <section className="usb-view usb-theme" aria-label="Theme">
      <div className="usb-columns usb-sections">
        <section className="usb-panel" aria-label="Colours">
          <h2>Colours</h2>
          <p className="usb-hint">
            These colours apply to both the web dashboard and the USB screen. They are saved as you
            change them. A colour is written #rrggbb: pick it, or type the code and leave the field.
            The USB screen uses the new colours after a restart of the daemon.
          </p>
          {(catalog.palette || []).map((entry) => (
            <ColourRow
              key={entry.name}
              entry={entry}
              value={colors[entry.name] ?? entry.default}
              disabled={saving}
              onPick={(value) => apply(setColor(draft, entry.name, value))}
              onType={(text) => apply(setColor(draft, entry.name, text))}
            />
          ))}
          <div className="usb-row">
            <button
              type="button"
              className="primary"
              disabled={saving}
              onClick={() => setConfirmReset(true)}
            >
              Reset colours
            </button>
          </div>
          {confirmReset ? (
            <div className="confirm-overlay">
              <div className="confirm-box" role="alertdialog" aria-label="Confirm the reset of the colours">
                <p>Reset every colour to its default?</p>
                <div className="confirm-actions">
                  <button
                    type="button"
                    className="primary"
                    onClick={() => {
                      setConfirmReset(false);
                      apply(resetColours(draft, catalog));
                    }}
                  >
                    Confirm
                  </button>
                  <button type="button" className="action-cancel" onClick={() => setConfirmReset(false)}>
                    Cancel
                  </button>
                </div>
              </div>
            </div>
          ) : null}
        </section>
      </div>

      {message.text ? (
        <p className={message.ok ? "usb-message" : "usb-message usb-error"} role="status">{message.text}</p>
      ) : null}
      {errors.length > 0 ? (
        <div className="usb-errors" role="alert">
          <p>The colours cannot be saved yet:</p>
          <ul>{errors.map((error) => <li key={error}>{error}</li>)}</ul>
        </div>
      ) : null}
      {saving ? <p className="usb-message" role="status">Saving…</p> : null}
    </section>
  );
}

// One colour: a native colour input (which only holds #rrggbb) and the code typed by hand.
// The code is applied when the user leaves the field or presses Enter; an invalid one stays
// in the field, with the message the view shows, until it is corrected.
function ColourRow({ entry, value, disabled, onPick, onType }) {
  const [text, setText] = useState(value);
  useEffect(() => {
    setText(value);
  }, [value]);
  return (
    <div className="usb-colour-row">
      <span>{entry.label}</span>
      <ColourWheel
        label={entry.label}
        value={swatchOf(value, entry.default)}
        disabled={disabled}
        onPick={onPick}
      />
      <input
        type="text"
        aria-label={`${entry.label} code`}
        value={text}
        maxLength={7}
        disabled={disabled}
        onChange={(event) => setText(event.target.value)}
        onBlur={() => onType(text)}
        onKeyDown={(event) => {
          if (event.key === "Enter") onType(text);
        }}
      />
    </div>
  );
}
