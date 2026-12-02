import { useState } from "react";
import { api } from "../../lib/api.js";
import { usePolling } from "../../hooks/usePolling.js";
import { addFeed, addPlace, refreshOf, setRefreshSeconds } from "../../lib/settings.js";
import { UI } from "../../lib/icons.js";
import { Notice } from "../common/Card.jsx";
import { deviceZone } from "../../lib/clock.js";
import { announceTimeZone, useTimeZone } from "../../hooks/useTimeZone.js";
import { writeTimeZone, zoneChoices } from "../../lib/timezone.js";

// The paired devices, managed from the computer only: a list, and a button to remove each.
function Devices() {
  const [version, setVersion] = useState(0);
  const [note, setNote] = useState("");
  const { data, error } = usePolling(() => api.sessions(), 15, [version]);

  async function revoke(id) {
    try {
      await api.revokeSession(id);
      setNote("The device is no longer paired.");
      setVersion((value) => value + 1);
    } catch (failure) {
      setNote(failure.message);
    }
  }

  // Managed from the computer only: on another device the section is not shown at all.
  if (error && error.status === 403) return null;
  return (
    <section className="settings-card">
      <h2><UI.online size={18} aria-hidden="true" /> Paired devices</h2>
      {data === null ? <Notice icon={UI.refresh}>Loading…</Notice> : null}
      {data && data.sessions.length === 0 ? (
        <Notice icon={UI.offline}>No device is paired yet. A device asks for a code from its page.</Notice>
      ) : null}
      <ul className="plain">
        {data?.sessions.map((session) => (
          <li key={session.id} className="device">
            <span>
              <strong>{session.label}</strong>
              <span className="muted"> · paired {new Date(session.created * 1000).toLocaleDateString()}</span>
            </span>
            <button type="button" className="ghost" onClick={() => revoke(session.id)}>
              <UI.remove size={14} aria-hidden="true" />
              Remove
            </button>
          </li>
        ))}
      </ul>
      {note ? <Notice>{note}</Notice> : null}
    </section>
  );
}

// The devices, the refresh rate, the news feeds and the places. There is no save button: each
// change is saved as soon as it is made (the server checks it). A change the server refuses is
// not kept: the form goes back to the saved values, and the error is shown.
//
// Props:
// - web: the saved browser section (feeds, places, refresh rate);
// - onSave({ feeds, places, refreshSeconds }): saves them, and resolves to true when saved;
// - status: the message of the last save, when it failed.
export default function Settings({ web, onSave, status, usbScreen, onUsbScreen }) {
  const [draft, setDraft] = useState({ feeds: web.feeds, places: web.places });
  const [refreshText, setRefreshText] = useState(String(refreshOf(web)));
  const [feedName, setFeedName] = useState("");
  const [feedUrl, setFeedUrl] = useState("");
  const [placeName, setPlaceName] = useState("");
  const [placeCity, setPlaceCity] = useState("");
  const [message, setMessage] = useState("");
  const zone = useTimeZone();
  // A feed or a place waiting for the user's confirmation before it is removed.
  const [askRemove, setAskRemove] = useState(null);

  // Removes the feed or place named, once confirmed; the change is saved like any other.
  function removeNamed(kind, name) {
    setAskRemove(null);
    if (kind === "feed") commit({ ...draft, feeds: draft.feeds.filter((item) => item.name !== name) });
    else commit({ ...draft, places: draft.places.filter((item) => item.name !== name) });
  }

  // A change of feeds or places: checked here first, then saved. Refused: the form returns to
  // the saved list.
  async function commit(next) {
    setDraft(next);
    setMessage("");
    const ok = await onSave({ feeds: next.feeds, places: next.places, refreshSeconds: refreshOf(web) });
    if (!ok) setDraft({ feeds: web.feeds, places: web.places });
  }

  // Adding a feed or a place: an invalid entry is shown and nothing is saved.
  function add(result) {
    if (result.error) return setMessage(result.error);
    return commit(result.web);
  }

  // The refresh rate is saved when the field is left (or Enter is pressed), once it is valid.
  async function commitRefresh() {
    const refresh = setRefreshSeconds(web, refreshText);
    if (refresh.error) return setMessage(refresh.error);
    setMessage("");
    if (refresh.web.refresh_seconds === refreshOf(web)) return undefined;
    const ok = await onSave({
      feeds: draft.feeds,
      places: draft.places,
      refreshSeconds: refresh.web.refresh_seconds,
    });
    if (!ok) setRefreshText(String(refreshOf(web)));
    return undefined;
  }

  return (
    <section className="settings">
      <div className="settings-col">
      <Devices />
      <section className="settings-card">
      <h2>Time zone of this device</h2>
      <p className="muted">The clock in the header shows this device's time. Leave it on its own zone, or choose another one.</p>
      <div className="inline">
        <label>
          Zone
          <select
            value={zone}
            onChange={(event) => {
              writeTimeZone(window.localStorage, event.target.value);
              announceTimeZone();
            }}
          >
            <option value="">This device ({deviceZone()})</option>
            {zoneChoices().map((zone) => (
              <option key={zone} value={zone}>{zone}</option>
            ))}
          </select>
        </label>
      </div>

      </section>
      <section className="settings-card">
      <h2><UI.refresh size={18} aria-hidden="true" /> Refresh</h2>
      <div className="inline">
        <label>
          Refresh every (seconds)
          <input
            type="number"
            min={1}
            max={60}
            step={1}
            value={refreshText}
            onChange={(event) => setRefreshText(event.target.value)}
            onBlur={commitRefresh}
            onKeyDown={(event) => {
              if (event.key === "Enter") commitRefresh();
            }}
          />
        </label>
      </div>

      </section>
      </div>
      <div className="settings-col">
      <section className="settings-card">
      <h2><UI.web size={18} aria-hidden="true" /> News feeds</h2>
      <ul className="saved-list">
        {draft.feeds.map((feed) => (
          <li key={feed.name}>
            <strong>{feed.name}</strong> <span className="muted">{feed.url}</span>{" "}
            <button
              type="button"
              className="action action-remove saved-remove"
              aria-label={`Remove ${feed.name}`}
              onClick={() => setAskRemove({ kind: "feed", name: feed.name })}
            >
              <UI.remove size={14} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      <form
        className="inline"
        onSubmit={(event) => {
          event.preventDefault();
          add(addFeed(draft, { name: feedName, url: feedUrl }));
        }}
      >
        <label>
          Name
          <input value={feedName} onChange={(event) => setFeedName(event.target.value)} />
        </label>
        <label>
          Address (https://…)
          <input type="url" value={feedUrl} onChange={(event) => setFeedUrl(event.target.value)} />
        </label>
        <button type="submit" className="action action-add" aria-label="Add feed"><UI.add size={16} aria-hidden="true" /></button>
      </form>

      </section>
      <section className="settings-card">
      {askRemove?.kind === "feed" ? (
        <RemovalAsk
          name={askRemove.name}
          onConfirm={() => removeNamed("feed", askRemove.name)}
          onCancel={() => setAskRemove(null)}
        />
      ) : null}

      <h2><UI.place size={18} aria-hidden="true" /> Places (for the weather and the forecasts)</h2>
      <ul className="saved-list">
        {draft.places.map((place) => (
          <li key={place.name}>
            <strong>{place.name}</strong>{" "}
            <span className="muted">{place.city}</span>{" "}
            <button
              type="button"
              className="action action-remove saved-remove"
              aria-label={`Remove ${place.name}`}
              onClick={() => setAskRemove({ kind: "place", name: place.name })}
            >
              <UI.remove size={14} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      <form
        className="inline"
        onSubmit={(event) => {
          event.preventDefault();
          add(addPlace(draft, { name: placeName, city: placeCity }));
        }}
      >
        <label>
          Name
          <input value={placeName} onChange={(event) => setPlaceName(event.target.value)} />
        </label>
        <label>
          City
          <input value={placeCity} onChange={(event) => setPlaceCity(event.target.value)} />
        </label>
        <button type="submit" className="action action-add" aria-label="Add place"><UI.add size={16} aria-hidden="true" /></button>
      </form>

      {askRemove?.kind === "place" ? (
        <RemovalAsk
          name={askRemove.name}
          onConfirm={() => removeNamed("place", askRemove.name)}
          onCancel={() => setAskRemove(null)}
        />
      ) : null}
      </section>
      </div>
      {message ? <Notice icon={UI.problem}>{message}</Notice> : null}
      <section className="settings-card settings-usb">
      <h2>USB screen editor</h2>
      <div className="switch-row">
        <button
          type="button"
          role="switch"
          aria-checked={usbScreen}
          className={usbScreen ? "toggle on" : "toggle"}
          onClick={() => onUsbScreen(!usbScreen)}
        >
          {usbScreen ? "On" : "Off"}
        </button>
        <span>
          <strong>USB screen editor</strong>
          <span className="muted">
            For an external monitoring screen connected on a COM port. Turn it off to hide the USB screen
            menu from Options when the web interface is used on its own.
          </span>
        </span>
      </div>

      {status ? <Notice icon={UI.problem}>{status}</Notice> : null}
      </section>
    </section>
  );
}

// The question asked before a feed or a place is removed: a popup with Confirm and Cancel.
function RemovalAsk({ name, onConfirm, onCancel }) {
  return (
    <div className="confirm-overlay">
      <div className="confirm-box" role="alertdialog" aria-label={`Confirm the removal of ${name}`}>
        <p>Remove <strong>{name}</strong>? The displays that use it are removed too.</p>
        <div className="confirm-actions">
          <button type="button" className="primary" onClick={onConfirm}>Confirm</button>
          <button type="button" className="action-cancel" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </div>
  );
}
