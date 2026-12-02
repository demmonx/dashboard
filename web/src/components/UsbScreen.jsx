import { useEffect, useMemo, useRef, useState } from "react";
import "../usbScreen.css";
import { swatchOf } from "../configuration.js";
import { UI } from "../icons.js";
import {
  addPage,
  addWidget,
  applyPositions,
  boxOf,
  describePlan,
  hotkeyError,
  kindOf,
  moveWidget,
  movePage,
  nextPageName,
  optionError,
  pagesOf,
  planMove,
  removePage,
  removeWidget,
  renamePage,
  screenOf,
  sectionOf,
  setHotkey,
  setOption,
  setPageHotkey,
  useDefaults,
  validateDocument,
} from "../usbScreen.js";

// The browser editor of the USB screen. A left column holds two sub-menus: "Pages" (the
// pages, the preview, the widgets and their options) and "Shortcuts" (the global shortcuts,
// the timer actions and each page's shortcut). It edits a copy of the configuration
// document: nothing reaches the server until Save, which hands the whole document to
// onSave. The logic (adding, moving, checking, shortcuts...) is in usbScreen.js; this file
// only draws it and turns the user's actions into calls to that logic. The colours are
// edited in the Theme view; here they only colour the preview.
//
// Props:
// - settings: the whole document (the result of GET /settings);
// - catalog: the description of the screen, the widget kinds, the palette, the shortcuts
//   and the defaults (GET /usb/catalog);
// - onSave(document): called with the edited document when the user saves;
// - saving: true while the save is in progress (disables the buttons);
// - initialSection: the sub-menu shown first ("pages" by default, or "shortcuts").
export default function UsbScreen({ settings, catalog, onSave, saving, initialSection = "pages" }) {
  const [draft, setDraft] = useState(settings);
  const [section, setSection] = useState(() => sectionOf(initialSection));
  const [pageIndex, setPageIndex] = useState(0);
  const [widgetId, setWidgetId] = useState(null);
  const [message, setMessage] = useState({ text: "", ok: true });
  const [newKind, setNewKind] = useState("");
  const [pageNameText, setPageNameText] = useState("");
  // The layout's two switches, as in the former tkinter editor: both on by default.
  const [magnet, setMagnet] = useState(true);
  const [snapping, setSnapping] = useState(true);
  // While a widget is dragged: where it is drawn, the other widgets that move with it, the
  // snapping guides and what releasing would do. Shown before the drop is applied.
  const [dragging, setDragging] = useState(null);
  // The pointer's start and the screen's scale, kept out of the state: they do not
  // need a redraw, and the pointer handlers read them at once.
  const dragRef = useRef(null);
  const screenRef = useRef(null);

  // A new document from the server (after a save, or a reload) replaces the draft.
  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  useEffect(() => {
    if (catalog && !newKind && catalog.widgets.length > 0) setNewKind(catalog.widgets[0].name);
  }, [catalog, newKind]);

  // The rename field follows the page shown, and the document it is part of.
  const pages = pagesOf(draft);
  const index = Math.min(pageIndex, Math.max(pages.length - 1, 0));
  useEffect(() => {
    setPageNameText(pagesOf(draft)[index]?.name ?? "");
  }, [draft, index]);

  // Hooks come before the early return below, so that their order never changes.
  const errors = useMemo(() => (catalog ? validateDocument(draft, catalog) : []), [draft, catalog]);
  const zones = useMemo(
    () => (typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : []),
    [],
  );

  if (!catalog) return <p className="usb-empty">Loading the screen description...</p>;

  const page = pages[index];
  const widgets = page ? page.widgets || [] : [];
  const selected = widgets.find((widget) => widget.id === widgetId) || null;
  const screen = screenOf(catalog);
  // The palette colours of the document, drawn on the preview as the tkinter model does.
  const colors = draft.colors || {};
  const screenStyle = {
    aspectRatio: `${screen.width} / ${screen.height}`,
    "--usb-bg": swatchOf(colors.bg, "#0a0e11"),
    "--usb-card": swatchOf(colors.card, "#18232a"),
    "--usb-cyan": swatchOf(colors.cyan, "#6fd6e8"),
    "--usb-accent": swatchOf(colors.accent, "#ff6b1a"),
  };
  // The shortcut groups, in the order the catalog gives them (the Pages group first).
  const groups = [...new Set((catalog.hotkeys || []).map((entry) => entry.group))];

  // Applies an operation's answer: a new document, or an error shown to the user.
  function apply(result) {
    if (result.error) {
      setMessage({ text: result.error, ok: false });
      return;
    }
    setDraft(result.document);
    setMessage({ text: "", ok: true });
  }

  function selectPage(next) {
    setPageIndex(next);
    setWidgetId(null);
  }

  // The pointer's position in screen pixels, from the box that was grabbed. The plan (what a
  // drop would do) is recomputed at each move and kept in the ref, which the pointer-up
  // handler reads at once; the state only drives the redraw.
  function startDrag(event, widget) {
    setWidgetId(widget.id);
    const rect = screenRef.current.getBoundingClientRect();
    event.currentTarget.setPointerCapture(event.pointerId);
    const box = boxOf(widget, catalog);
    dragRef.current = {
      id: widget.id,
      startX: event.clientX,
      startY: event.clientY,
      originX: widget.x,
      originY: widget.y,
      scaleX: screen.width / rect.width,
      scaleY: screen.height / rect.height,
      plan: null,
      width: box?.width ?? 0,
      height: box?.height ?? 0,
    };
    setDragging({ id: widget.id, x: widget.x, y: widget.y, guides: [], message: "" });
  }

  function moveDrag(event) {
    const drag = dragRef.current;
    if (!drag) return;
    // The pointer's position in screen pixels; planMove keeps the box on the screen, snaps it
    // when snapping is on (Ctrl turns it off for this move, as in the former tkinter editor).
    const x = drag.originX + (event.clientX - drag.startX) * drag.scaleX;
    const y = drag.originY + (event.clientY - drag.startY) * drag.scaleY;
    const plan = planMove(widgets, drag.id, x, y, catalog, {
      magnet,
      snap: snapping && !event.ctrlKey,
    });
    drag.plan = plan;
    const at = plan.error ? { x: drag.originX, y: drag.originY } : (plan.positions[drag.id] ?? { x: drag.originX, y: drag.originY });
    setDragging({
      id: drag.id,
      x: at.x,
      y: at.y,
      positions: plan.error ? {} : plan.positions,
      guides: plan.guides ?? [],
      message: describePlan({ ...plan, widgetId: drag.id }),
    });
  }

  function endDrag() {
    const drag = dragRef.current;
    dragRef.current = null;
    setDragging(null);
    if (!drag || !drag.plan) return;
    // A refused plan leaves everything where it was: the widget goes back.
    if (drag.plan.error) {
      setMessage({ text: drag.plan.error, ok: false });
      return;
    }
    apply(applyPositions(draft, index, drag.plan.positions));
  }

  // The arrow keys move the selected widget by one pixel, with the magnet's rules and no
  // snapping, as the former tkinter editor does.
  function nudge(event, widget) {
    const steps = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    apply(moveWidget(draft, index, widget.id, widget.x + step[0], widget.y + step[1], catalog, { magnet, snap: false }));
  }

  // The box drawn for a widget: while it is dragged, where the plan puts it, and the other
  // widgets the plan pushes or swaps are drawn at their new places too.
  function shown(widget) {
    if (dragging && dragging.positions && dragging.positions[widget.id]) {
      return { ...widget, ...dragging.positions[widget.id] };
    }
    if (dragging && dragging.id === widget.id) return { ...widget, x: dragging.x, y: dragging.y };
    return widget;
  }

  // One sub-menu button of the left column: its icon, then its label.
  function submenu(name, label, Icon) {
    const active = section === name;
    return (
      <button
        type="button"
        className={active ? "tab active" : "tab"}
        aria-pressed={active}
        onClick={() => setSection(name)}
      >
        <Icon aria-hidden="true" size={18} />
        {label}
      </button>
    );
  }

  return (
    <section className="usb-view usb-layout" aria-label="USB screen pages" style={screenStyle}>
      <nav className="usb-submenu" aria-label="USB screen sections">
        {submenu("pages", "Pages", UI.pages)}
        {submenu("shortcuts", "Shortcuts", UI.keyboard)}
      </nav>

      <div className="usb-content">
        {section === "pages" ? (
          <div className="usb-columns usb-layout-pages">
            <aside className="usb-pages" aria-label="Pages">
              <h2>Pages</h2>
              <ol className="usb-page-list">
                {pages.map((item, number) => (
                  <li key={`${number}-${item.name}`}>
                    <button
                      type="button"
                      className={number === index ? "usb-page-button active" : "usb-page-button"}
                      aria-pressed={number === index}
                      onClick={() => selectPage(number)}
                    >
                      {item.name}
                    </button>
                  </li>
                ))}
              </ol>
              <div className="usb-row">
                <button type="button" disabled={saving || index === 0} onClick={() => apply(movePage(draft, index, -1))}>Move up</button>
                <button type="button" disabled={saving || index >= pages.length - 1} onClick={() => apply(movePage(draft, index, 1))}>Move down</button>
              </div>
              <form
                className="usb-stack"
                onSubmit={(event) => {
                  event.preventDefault();
                  apply(renamePage(draft, index, pageNameText));
                }}
              >
                <label>
                  Name of the page
                  <input value={pageNameText} onChange={(event) => setPageNameText(event.target.value)} maxLength={60} />
                </label>
                <button type="submit" disabled={saving || !page}>Rename</button>
              </form>
              <button
                type="button"
                className="ghost"
                disabled={saving || pages.length <= 1}
                onClick={() => {
                  // Asked first, as the former tkinter editor does: the page's widgets go with it.
                  if (!window.confirm(`Delete the page "${page.name}" and its widgets?`)) return;
                  apply(removePage(draft, index));
                  setPageIndex(0);
                  setWidgetId(null);
                }}
              >
                Remove this page
              </button>
              <button
                type="button"
                onClick={() => {
                  // The new page is the last one: its place is the number of pages before it.
                  const result = addPage(draft, nextPageName(draft));
                  apply(result);
                  if (!result.error) selectPage(pages.length);
                }}
                disabled={saving}
              >
                Add page
              </button>
            </aside>

            <div className="usb-preview-column">
              <div className="usb-screen" ref={screenRef}>
                {widgets.map((widget) => {
                  const drawn = shown(widget);
                  const box = boxOf(drawn, catalog);
                  if (!box) return null;
                  const kind = kindOf(catalog, widget.type);
                  const classes = ["usb-box"];
                  if (selected && selected.id === widget.id) classes.push("selected");
                  return (
                    <button
                      key={widget.id}
                      type="button"
                      className={classes.join(" ")}
                      aria-label={`${kind ? kind.label : widget.type} (${widget.id})`}
                      style={{
                        left: `${(box.x / screen.width) * 100}%`,
                        top: `${(box.y / screen.height) * 100}%`,
                        width: `${(box.width / screen.width) * 100}%`,
                        height: `${(box.height / screen.height) * 100}%`,
                      }}
                      onPointerDown={(event) => startDrag(event, widget)}
                      onPointerMove={moveDrag}
                      onPointerUp={endDrag}
                      onPointerCancel={endDrag}
                      onKeyDown={(event) => nudge(event, widget)}
                    >
                      <span>{kind ? kind.label : widget.type}</span>
                    </button>
                  );
                })}
                {dragging && dragging.guides.map((guide) => (
                  <span
                    key={`${guide.axis}-${guide.at}`}
                    className={guide.axis === "x" ? "usb-guide usb-guide-x" : "usb-guide usb-guide-y"}
                    style={guide.axis === "x"
                      ? { left: `${(guide.at / screen.width) * 100}%` }
                      : { top: `${(guide.at / screen.height) * 100}%` }}
                  />
                ))}
              </div>
              <p className="usb-hint" role="status">
                {dragging && dragging.message
                  ? dragging.message
                  : `${screen.width} by ${screen.height} pixels. Drag a box to move it; the arrow keys move the selected one by a pixel.`}
              </p>
              <div className="usb-switches">
                <label className="usb-check">
                  <input type="checkbox" checked={magnet} onChange={(event) => setMagnet(event.target.checked)} />
                  Magnet
                </label>
                <label className="usb-check">
                  <input type="checkbox" checked={snapping} onChange={(event) => setSnapping(event.target.checked)} />
                  Snap to edges
                </label>
              </div>
              <p className="usb-hint">
                Magnet: widgets in the way move aside, and dropping a widget on another of the same size swaps them;
                without room, it goes back where it was. With the magnet off, a widget goes exactly where dropped and
                overlaps are refused at save. Snapping: edges align within 4 pixels; hold Ctrl to turn it off.
              </p>
            </div>

            <aside className="usb-panel" aria-label="Widgets">
              <h2>Widgets</h2>
              <ul className="usb-widget-list">
                {widgets.map((widget) => (
                  <li key={widget.id}>
                    <button
                      type="button"
                      className={selected && selected.id === widget.id ? "usb-widget-button active" : "usb-widget-button"}
                      aria-pressed={selected !== null && selected.id === widget.id}
                      onClick={() => setWidgetId(widget.id)}
                    >
                      {listText(catalog, widget)}
                    </button>
                  </li>
                ))}
              </ul>
              <div className="usb-row">
                <select aria-label="Kind of widget to add" value={newKind} onChange={(event) => setNewKind(event.target.value)}>
                  {catalog.widgets.map((kind) => (
                    <option key={kind.name} value={kind.name}>{kind.label}</option>
                  ))}
                </select>
                <button type="button" disabled={saving || !page} onClick={() => apply(addWidget(draft, index, newKind, catalog))}>
                  Add widget
                </button>
              </div>

              {selected ? (
                <div className="usb-options">
                  <h3>Options: {listText(catalog, selected)}</h3>
                  {(kindOf(catalog, selected.type)?.options || []).map((option) => {
                    const value = selected.options[option.name];
                    const id = `usb-${selected.id}-${option.name}`;
                    const update = (next) => apply(setOption(draft, index, selected.id, option.name, next));
                    if (option.kind === "bool") {
                      return (
                        <label key={option.name} className="usb-check">
                          <input type="checkbox" checked={value === true} disabled={saving} onChange={(event) => update(event.target.checked)} />
                          {option.label}
                        </label>
                      );
                    }
                    const problem = optionError(option, value);
                    return (
                      <label key={option.name} className="usb-field">
                        <span className="usb-field-label">{option.label}</span>
                        {option.kind === "choice" ? (
                          <select id={id} value={String(value)} disabled={saving} onChange={(event) => update(event.target.value)}>
                            {option.choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
                          </select>
                        ) : option.kind === "int" ? (
                          <input id={id} type="number" min={option.minimum} max={option.maximum} value={String(value ?? "")} disabled={saving} onChange={(event) => update(event.target.value)} />
                        ) : option.kind === "timezone" ? (
                          <input id={id} list="usb-timezones" value={String(value ?? "")} disabled={saving} onChange={(event) => update(event.target.value)} />
                        ) : (
                          <input id={id} value={String(value ?? "")} disabled={saving} onChange={(event) => update(event.target.value)} />
                        )}
                        {problem ? <span className="usb-problem">{problem}</span> : null}
                      </label>
                    );
                  })}
                  {selected.type === "weather" ? (
                    <p className="usb-hint">Empty latitude and longitude: the city is looked up by name.</p>
                  ) : null}
                  <datalist id="usb-timezones">
                    {zones.map((zone) => <option key={zone} value={zone} />)}
                  </datalist>
                  <button type="button" className="ghost" disabled={saving} onClick={() => apply(removeWidget(draft, index, selected.id))}>
                    Remove this widget
                  </button>
                </div>
              ) : (
                <p className="usb-hint">Select a widget to change its options.</p>
              )}
            </aside>
          </div>
        ) : (
          <section className="usb-panel usb-shortcuts" aria-label="Shortcuts">
            <h2>Shortcuts</h2>
            {groups.map((group) => (
              <div key={group} className="usb-shortcut-group">
                <h3>{group}</h3>
                {(catalog.hotkeys || []).filter((entry) => entry.group === group).map((entry) => (
                  <ShortcutField
                    key={entry.action}
                    label={entry.label}
                    value={(draft.hotkeys || {})[entry.action] ?? ""}
                    catalog={catalog}
                    disabled={saving}
                    onChange={(text) => apply(setHotkey(draft, entry.action, text))}
                  />
                ))}
                {group === "Pages" ? pages.map((item, number) => (
                  <ShortcutField
                    key={`page-${number}`}
                    label={`Go to page: ${item.name}`}
                    value={item.hotkey ?? ""}
                    catalog={catalog}
                    disabled={saving}
                    onChange={(text) => apply(setPageHotkey(draft, number, text))}
                  />
                )) : null}
              </div>
            ))}
            <p className="usb-hint">
              A shortcut is modifiers and a key joined by +, for example ctrl+alt+right or ctrl+shift+f5
              (modifiers: ctrl, alt, shift, win). It works whichever program has the focus, so pick a
              combination no other program uses. Leave a field empty for no shortcut. The timer shortcuts act
              on every timer; "more" and "fewer minutes" change the length of a countdown by one minute, until
              the daemon is restarted.
            </p>
          </section>
        )}

        {message.text ? (
          <p className={message.ok ? "usb-message" : "usb-message usb-error"} role="status">{message.text}</p>
        ) : null}
        {errors.length > 0 ? (
          <div className="usb-errors" role="alert">
            <p>The screen cannot be saved yet:</p>
            <ul>{errors.map((error) => <li key={error}>{error}</li>)}</ul>
          </div>
        ) : null}

        <div className="usb-savebar">
          <button
            type="button"
            className="ghost"
            disabled={saving}
            onClick={() => {
              // Replaces the pages and shortcuts; the user still has to save.
              if (!window.confirm("Replace the pages and shortcuts with the defaults? Unsaved changes are lost.")) return;
              apply(useDefaults(draft, catalog));
              setPageIndex(0);
              setWidgetId(null);
            }}
          >
            Use defaults
          </button>
          <button type="button" className="ghost" disabled={saving} onClick={() => { setDraft(settings); setMessage({ text: "", ok: true }); }}>
            Discard changes
          </button>
          <button type="button" className="primary" disabled={saving || errors.length > 0} onClick={() => onSave(draft)}>
            {saving ? "Saving..." : "Save the USB screen"}
          </button>
        </div>
      </div>
    </section>
  );
}

// How a widget appears in the list: its kind's label, plus its identifier when it differs
// (as the former tkinter editor shows it).
function listText(catalog, widget) {
  const kind = kindOf(catalog, widget.type);
  const label = kind ? kind.label : widget.type;
  return label === widget.id || widget.id === widget.type ? label : `${label} (${widget.id})`;
}

// One shortcut: its label, and the text field. A problem with the text is shown beside it.
function ShortcutField({ label, value, catalog, disabled, onChange }) {
  const problem = hotkeyError(value, catalog);
  return (
    <label className="usb-field usb-shortcut">
      <span className="usb-field-label">{label}</span>
      <input value={value} disabled={disabled} placeholder="none" onChange={(event) => onChange(event.target.value)} />
      {problem ? <span className="usb-problem">{problem}</span> : null}
    </label>
  );
}
