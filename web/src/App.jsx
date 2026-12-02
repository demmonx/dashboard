import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./lib/api.js";
import Clock from "./components/common/Clock.jsx";
import Configuration from "./components/settings/Configuration.jsx";
import Dashboard from "./components/dashboard/Dashboard.jsx";
import Pairing from "./components/settings/Pairing.jsx";
import Settings from "./components/settings/Settings.jsx";
import UsbScreen from "./components/usb/UsbScreen.jsx";
import { Notice } from "./components/common/Card.jsx";
import { pageTitle } from "./lib/clock.js";
import { COLOUR_NAMES, paletteVars } from "./lib/theme.js";
import { usePolling } from "./hooks/usePolling.js";
import { useLock } from "./hooks/useLock.js";
import { UI } from "./lib/icons.js";
import { DEFAULT_REFRESH_SECONDS, refreshOf, removeDisplay, replaceFeedsAndPlaces, trimEmptyLastPage, setRefreshSeconds, webOf, withWeb } from "./lib/settings.js";
import "./styles/shell.css";
import "./styles/actions.css";

// The views of the Options menu, each with its icon. The dashboard is the default: its widgets
// are added and edited on the dashboard itself. "USB screen" edits the pages the physical screen
// shows, and "Configuration" the colours shared with the USB screen.
// The pages reached from the Options menu; the dashboard is reached by the title.
const VIEWS = [
  { id: "dashboard", label: "Dashboard", icon: UI.dashboard },
  { id: "usb", label: "USB screen", icon: UI.usb },
  { id: "settings", label: "Settings", icon: UI.settings },
  { id: "config", label: "Theme", icon: UI.look },
];

// The entries of the Options menu, in this order: Theme, USB screen, Settings (the dashboard is
// reached by the title, so it is not listed).
const OPTIONS = ["config", "usb", "settings"].map((id) => VIEWS.find((item) => item.id === id));

// A refused request for lack of a paired session: the page then asks the device to pair.
function isUnpaired(error) {
  return error instanceof ApiError && error.status === 401;
}

// The page: the settings from the API, the figures polled at the refresh rate of the
// settings (two seconds until they are read), and three views (the dashboard, the editor of
// its displays, the settings). A device that is not paired yet sees the pairing screen
// instead. Every change is saved through the API; the server checks it, and the answer
// becomes the page's document.
export default function App() {
  const [view, setView] = useState("dashboard");
  const [doc, setDoc] = useState(null);
  const [docError, setDocError] = useState(null);
  const [reloads, setReloads] = useState(0);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState({ text: "", ok: true });
  const [hostname, setHostname] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  // The layout lock lives in the header, next to the connection pill: a per-device choice,
  // locked by default so that nothing moves by accident.
  const [locked, setLocked] = useLock();
  const [catalog, setCatalog] = useState(null);
  // The latest document, read by the saves: a save started a moment ago has already
  // changed what the page shows, and must not be undone by the next one.
  const docRef = useRef(null);
  docRef.current = doc;

  useEffect(() => {
    let cancelled = false;
    setDocError(null);
    api.settings()
      .then((document) => { if (!cancelled) setDoc(document); })
      .catch((error) => { if (!cancelled) setDocError(error); });
    return () => { cancelled = true; };
  }, [reloads]);

  // The PC name, for the title. If the call fails the title stays "Dashboard".
  useEffect(() => {
    let cancelled = false;
    api.health()
      .then((info) => { if (!cancelled && info && typeof info.hostname === "string") setHostname(info.hostname); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  // What the USB screen and Configuration views offer (the palette, the widget kinds, the
  // defaults); read once, the first time one of those views is opened.
  useEffect(() => {
    if ((view !== "usb" && view !== "config") || catalog !== null) return;
    let cancelled = false;
    api.usbCatalog()
      .then((data) => { if (!cancelled) setCatalog(data); })
      .catch((error) => { if (!cancelled) setStatus({ text: `The screen description cannot be read: ${error.message}`, ok: false }); });
    return () => { cancelled = true; };
  }, [view, catalog]);

  // The look of the page follows the document: the palette colours become CSS variables on
  // the root element (set when present, removed when not), so the stylesheet's own values
  // apply to any colour the document does not set.
  useEffect(() => {
    if (!doc) return;
    const root = document.documentElement;
    const vars = paletteVars(doc.colors);
    for (const name of COLOUR_NAMES) {
      const variable = `--${name}`;
      if (vars[variable]) root.style.setProperty(variable, vars[variable]);
      else root.style.removeProperty(variable);
    }
  }, [doc]);

  const title = pageTitle(hostname);
  useEffect(() => { document.title = title; }, [title]);

  // The refresh rate comes from the settings; changing it restarts the polling.
  const refreshSeconds = doc ? refreshOf(webOf(doc)) : DEFAULT_REFRESH_SECONDS;
  const metrics = usePolling(() => api.metrics(), refreshSeconds, [reloads]);

  // A message of null is a silent save (the position of a display, saved as it is moved):
  // no message and no "saving" notice, but a failure is still shown.
  async function save(nextDocument, message = "Saved.") {
    const silent = message === null;
    if (!silent) setSaving(true);
    setStatus({ text: "", ok: true });
    try {
      const response = await api.saveSettings(nextDocument);
      setDoc(response.settings);
      if (!silent) {
        // The USB screen reads its pages again only when the daemon restarts.
        setStatus({ text: message, ok: true });
      }
      return true;
    } catch (error) {
      setStatus({ text: `Not saved: ${error.message}`, ok: false });
      return false;
    } finally {
      if (!silent) setSaving(false);
    }
  }

  const web = doc ? webOf(doc) : null;
  // The USB screen menu is hidden until the owner turns it on in Settings (off by default).
  const usbEnabled = web?.usb_screen === true;
  const visibleOptions = OPTIONS.filter((item) => item.id !== "usb" || usbEnabled);
  // The Options menu: its panel is closed by a click elsewhere on the page.
  const menuRef = useRef(null);
  useEffect(() => {
    if (!menuOpen) return undefined;
    function onPointer(event) {
      if (menuRef.current && !menuRef.current.contains(event.target)) setMenuOpen(false);
    }
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, [menuOpen]);
  const unpaired = isUnpaired(docError) || isUnpaired(metrics.error);
  // The connection pill: live when the figures arrive, otherwise the reason is shown.
  const live = !metrics.error && metrics.data !== null;
  const StatusIcon = live ? UI.online : UI.offline;

  return (
    <div className="page">
      <header className="top">
        <button
          type="button"
          className="brand brand-button"
          aria-label="Back to the dashboard"
          onClick={() => setView("dashboard")}
        >
          <span className="brand-mark" aria-hidden="true"><UI.computer size={18} strokeWidth={2.2} /></span>
          <div>
            <h1>{hostname || "Dashboard"}</h1>
          </div>
        </button>
        <div className="top-center">
          <Clock />
        </div>
        <div className="top-right">
          {!unpaired ? (
            <button
              type="button"
              className={locked ? "pill lock-pill" : "pill lock-pill unlocked"}
              aria-pressed={!locked}
              aria-label={locked ? "Unlock the layout to move and resize the displays" : "Lock the layout"}
              onClick={() => setLocked(!locked)}
            >
              {locked ? <UI.lock size={14} aria-hidden="true" /> : <UI.unlock size={14} aria-hidden="true" />}
              {locked ? "Locked" : "Unlocked"}
            </button>
          ) : null}
          <span className={live ? "pill live" : "pill"} role="status">
            <StatusIcon size={14} aria-hidden="true" />
            {live ? "Live" : unpaired ? "Pairing needed" : "Waiting for the service"}
          </span>
          {!unpaired ? (
            <div className="menu" ref={menuRef}>
              <button
                type="button"
                className="menu-button"
                aria-label="Options"
                title="Options"
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((open) => !open)}
              >
                <UI.settings size={16} strokeWidth={2} aria-hidden="true" />
              </button>
              {menuOpen ? (
                <ul className="menu-panel" role="menu">
                  {visibleOptions.map((item) => {
                    const Icon = item.icon;
                    return (
                      <li key={item.id} role="none">
                        <button
                          type="button"
                          role="menuitem"
                          className={view === item.id ? "menu-item active" : "menu-item"}
                          onClick={() => { setView(item.id); setMenuOpen(false); }}
                        >
                          <Icon size={16} strokeWidth={2} aria-hidden="true" />
                          <span>{item.label}</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </div>
          ) : null}
        </div>
      </header>

      {unpaired ? <Pairing onPaired={() => setReloads((value) => value + 1)} /> : null}

      {!unpaired && docError ? (
        <Notice icon={UI.problem}>The settings cannot be read: {docError.message}</Notice>
      ) : null}
      {!unpaired && web === null && !docError ? <Notice icon={UI.refresh}>Loading…</Notice> : null}

      {!unpaired && web !== null && view === "dashboard" ? (
        <Dashboard
          web={web}
          locked={locked}
          snapshot={metrics.data}
          onSave={(nextWeb) => save(withWeb(docRef.current, nextWeb), null)}
          onRemove={(id) => save(withWeb(docRef.current, trimEmptyLastPage(removeDisplay(webOf(docRef.current), id))), null)}
        />
      ) : null}


      {!unpaired && web !== null && usbEnabled && view === "usb" && catalog !== null ? (
        <UsbScreen
          settings={doc}
          catalog={catalog}
          saving={saving}
          onSave={(nextDocument) => save(nextDocument, "")}
        />
      ) : null}
      {!unpaired && view === "usb" && catalog === null ? <Notice icon={UI.refresh}>Loading…</Notice> : null}

      {!unpaired && web !== null && view === "config" && catalog !== null ? (
        <Configuration
          settings={doc}
          catalog={catalog}
          saving={saving}
          onSave={(nextDocument) => save(nextDocument, null)}
        />
      ) : null}
      {!unpaired && view === "config" && catalog === null ? <Notice icon={UI.refresh}>Loading…</Notice> : null}

      {!unpaired && web !== null && view === "settings" ? (
        <Settings
          usbScreen={usbEnabled}
          onUsbScreen={(enabled) => save(withWeb(docRef.current, { ...webOf(docRef.current), usb_screen: enabled }), null)}
          web={web}
          saving={saving}
          status={status.text}
          onSave={({ feeds, places, refreshSeconds: nextRefresh }) => {
            // The settings page has already checked the refresh rate; the API checks it again.
            const changed = setRefreshSeconds(
              replaceFeedsAndPlaces(webOf(docRef.current), feeds, places),
              nextRefresh,
            );
            if (changed.error) return setStatus({ text: changed.error, ok: false });
            return save(withWeb(docRef.current, changed.web), null);
          }}
        />
      ) : null}

      {!unpaired && view !== "settings" && status.text ? (
        <p className={status.ok ? "status" : "status error"} role="status">
          {status.ok ? <UI.ok size={14} aria-hidden="true" /> : <UI.problem size={14} aria-hidden="true" />}
          {status.text}
        </p>
      ) : null}
      {!unpaired && saving && view !== "settings" ? (
        <p className="status muted-status"><UI.refresh size={14} aria-hidden="true" />Saving…</p>
      ) : null}
    </div>
  );
}
