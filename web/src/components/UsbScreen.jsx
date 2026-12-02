import { useEffect, useMemo, useRef, useState } from "react";
import "../usbScreen.css";
import { swatchOf } from "../configuration.js";
import { UI, WIDGET_ICONS } from "../icons.js";
import {
  addPage,
  addWidget,
  applyPositions,
  boxOf,
  describePlan,
  hotkeyError,
  defaultOptions,
  kindOf,
  moveWidget,
  arrangeAutomatically,
  nextPageName,
  optionError,
  pageDropIndex,
  rowShift,
  pagesOf,
  planMove,
  removePage,
  removeWidget,
  renamePage,
  reorderPages,
  screenOf,
  sectionOf,
  setHotkey,
  setWidgetOptions,
  isDefaultDocument,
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
// More widgets than this and their list becomes a drop-down list, as the pages do.
const WIDGET_LIST_MAX = 6;

// More pages than this and the list becomes a drop-down list: the rows would not fit beside the
// preview, so a page is chosen from the list instead of being dragged.
const PAGE_LIST_MAX = 4;

export default function UsbScreen({ settings, catalog, onSave, saving, initialSection = "pages" }) {
  const [draft, setDraft] = useState(settings);
  const [section, setSection] = useState(() => sectionOf(initialSection));
  const [pageIndex, setPageIndex] = useState(0);
  const [widgetId, setWidgetId] = useState(null);
  const [message, setMessage] = useState({ text: "", ok: true });
  // The layout's two switches, as in the former tkinter editor: both on by default.
  // The magnet and the edge snapping are always on: there is no switch for them.
  const magnet = true;
  const snapping = true;
  // While a widget is dragged: where it is drawn, the other widgets that move with it, the
  // snapping guides and what releasing would do. Shown before the drop is applied.
  const [dragging, setDragging] = useState(null);
  // A removal waiting for the user's Confirm: the question shown and what Confirm does.
  const [asking, setAsking] = useState(null);
  // The Pages popup (Add or Edit): null when closed, else { mode, text, error, index }.
  const [popup, setPopup] = useState(null);
  // The popup that adds a widget: open or closed.
  const [addingWidget, setAddingWidget] = useState(false);
  // The kind and the options chosen in that popup, and the problem to show in it.
  const [addDraft, setAddDraft] = useState({ kind: "", options: {} });
  const [addError, setAddError] = useState("");
  // The options popup of the selected widget: its id, a copy of its options being edited, and the
  // problem to show. Nothing reaches the document until Confirm is pressed.
  const [optionsEdit, setOptionsEdit] = useState(null);
  // A page dragged with the pointer: its row, how far the pointer moved and the row it would
  // be dropped in front of. Drawn while the pointer is down.
  const [pageDrag, setPageDrag] = useState(null);
  // The pointer's start and the screen's scale, kept out of the state: they do not
  // need a redraw, and the pointer handlers read them at once.
  const dragRef = useRef(null);
  const screenRef = useRef(null);
  const pageDragRef = useRef(null);
  const pageRowRefs = useRef([]);
  // Set when a page drag ends, so that the click the release makes does not select a page.
  const suppressClick = useRef(false);

  // A new document from the server (after a save, or a reload) replaces the draft.
  useEffect(() => {
    setDraft(settings);
  }, [settings]);


  // The page shown, clamped to the pages that exist.
  const pages = pagesOf(draft);
  const index = Math.min(pageIndex, Math.max(pages.length - 1, 0));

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
  // Use defaults is off while the document already is the default one.
  const atDefaults = isDefaultDocument(draft, catalog);
  // The widget whose options popup is open (it stays the same widget while the popup is shown).
  const edited = widgets.find((widget) => widget.id === optionsEdit?.id) || null;
  const screen = screenOf(catalog);
  // The palette colours of the document, drawn on the preview as the tkinter model does.
  const colors = draft.colors || {};
  // The aspect ratio belongs to the drawing itself (.usb-screen): on the section it would not
  // give the drawing any height, because the drawing's children are all absolutely placed.
  const drawStyle = { aspectRatio: `${screen.width} / ${screen.height}` };
  const screenStyle = {
    "--usb-bg": swatchOf(colors.bg, "#0a0e11"),
    "--usb-card": swatchOf(colors.card, "#18232a"),
    "--usb-cyan": swatchOf(colors.cyan, "#6fd6e8"),
    "--usb-accent": swatchOf(colors.accent, "#ff6b1a"),
  };
  // The shortcut groups, in the order the catalog gives them (the Pages group first).
  const groups = [...new Set((catalog.hotkeys || []).map((entry) => entry.group))];
  // The add popup opens on the first kind, with its defaults; a change of kind resets the options.
  function openAddWidget() {
    const kind = catalog.widgets[0]?.name || "";
    setAddDraft({ kind, options: defaultOptions(catalog, kind) });
    setAddError("");
    setAddingWidget(true);
  }

  function chooseAddKind(kind) {
    setAddDraft({ kind, options: defaultOptions(catalog, kind) });
    setAddError("");
  }

  // The options popup opens on a copy of the selected widget's options.
  function openOptionsEdit() {
    if (!selected) return;
    setOptionsEdit({ id: selected.id, options: { ...selected.options }, error: "" });
  }

  // Confirm applies all the options at once; an invalid one keeps the popup open with its message.
  function submitOptionsEdit(event) {
    event.preventDefault();
    if (!optionsEdit) return;
    const result = setWidgetOptions(draft, index, optionsEdit.id, optionsEdit.options, catalog);
    if (result.error) {
      setOptionsEdit({ ...optionsEdit, error: result.error });
      return;
    }
    applyLive(result);
    setOptionsEdit(null);
  }

  function submitAddWidget(event) {
    event.preventDefault();
    const result = addWidget(draft, index, addDraft.kind, catalog, addDraft.options);
    if (result.error) {
      setAddError(result.error);
      return;
    }
    apply(result);
    setAddingWidget(false);
  }

  // Applies an operation's answer: a new document, or an error shown to the user.
  function apply(result) {
    if (result.error) {
      setMessage({ text: result.error, ok: false });
      return;
    }
    setDraft(result.document);
    setMessage({ text: "", ok: true });
  }

  // Shortcuts and the options of a widget are safe to change at once: a valid change is saved as it
  // is made, with no confirmation. An invalid one stays in its field, with its message, and is not saved.
  // Adding, removing and moving are applied with the Apply button instead.
  function applyLive(result) {
    if (result.error) {
      setMessage({ text: result.error, ok: false });
      return;
    }
    setDraft(result.document);
    if (validateDocument(result.document, catalog).length === 0) {
      setMessage({ text: "", ok: true });
      onSave(result.document);
    }
  }

  function selectPage(next) {
    setPageIndex(next);
    setWidgetId(null);
  }

  // A page row is dragged with the pointer (pointer events, not HTML5 drag and drop, which
  // does not work on touch screens). The rows' middles are measured once, at the start, so
  // that the target row does not move with the row being dragged.
  function startPageDrag(event, number) {
    if (saving) return;
    suppressClick.current = false;
    event.currentTarget.setPointerCapture(event.pointerId);
    const mids = pages.map((_page, row) => {
      const element = pageRowRefs.current[row];
      if (!element) return Infinity;
      const rect = element.getBoundingClientRect();
      return rect.top + rect.height / 2;
    });
    pageDragRef.current = { from: number, startY: event.clientY, mids, moved: false, target: number };
  }

  function movePageDrag(event) {
    const drag = pageDragRef.current;
    if (!drag) return;
    const dy = event.clientY - drag.startY;
    if (Math.abs(dy) > 4) drag.moved = true;
    // The distance between two rows, measured at the start of the drag: the rows that move aside
    // jump by exactly this much.
    const step = drag.mids.length > 1 ? drag.mids[1] - drag.mids[0] : Infinity;
    // The target row: the first row whose middle is below the pointer; the rows above it are
    // counted, which is the place the page would be dropped in front of.
    drag.target = drag.mids.filter((mid) => mid < event.clientY).length;
    setPageDrag({ from: drag.from, dy, target: drag.target, step });
  }

  function endPageDrag() {
    const drag = pageDragRef.current;
    pageDragRef.current = null;
    setPageDrag(null);
    if (!drag || !drag.moved) return; // a tap, not a drag: the click selects the page
    suppressClick.current = true;
    const to = pageDropIndex(drag.from, drag.target);
    const result = reorderPages(draft, drag.from, to);
    apply(result);
    // The moved page stays the selected one, wherever it lands.
    if (!result.error && to !== drag.from) selectPage(to);
  }

  // The Pages popups: Add (a new page, named like nextPageName suggests) and Edit (the name
  // of the selected page). The error of the operation stays in the popup until it is valid.
  function openAdd() {
    setPopup({ mode: "add", text: nextPageName(draft), error: "", index: pages.length });
  }

  function openEdit() {
    if (!page) return;
    setPopup({ mode: "edit", text: page.name, error: "", index });
  }

  function submitPopup(event) {
    event.preventDefault();
    if (!popup) return;
    const result = popup.mode === "add"
      ? addPage(draft, popup.text)
      : renamePage(draft, popup.index, popup.text);
    if (result.error) {
      setPopup({ ...popup, error: result.error });
      return;
    }
    apply(result);
    setPopup(null);
    if (popup.mode === "add") selectPage(pages.length);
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
              <h2 className="usb-heading">
                <UI.pages size={16} aria-hidden="true" /> Pages
                {/* The order of the pages, explained on demand: the next and previous page shortcuts follow it. */}
                <span
                  className="usb-info"
                  role="img"
                  aria-label="Drag a page to change its place: the next and previous page shortcuts follow this order."
                  title="Drag a page to change its place: the next and previous page shortcuts follow this order."
                >
                  <UI.info size={14} aria-hidden="true" />
                </span>
              </h2>
              <div className="usb-action-pair">
                <button
                  type="button"
                  className="action action-add"
                  aria-label="Add page"
                  title="Add page"
                  disabled={saving}
                  onClick={openAdd}
                >
                  <UI.add size={16} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="action action-edit"
                  aria-label="Edit page"
                  title="Edit page"
                  disabled={saving || !page}
                  onClick={openEdit}
                >
                  <UI.edit size={16} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="action action-remove"
                  aria-label="Remove page"
                  title="Remove page"
                  disabled={saving || pages.length <= 1}
                  onClick={() => {
                    // Asked first, as the former tkinter editor does: the page's widgets go with it.
                    setAsking({
                      text: `Delete the page "${page.name}" and its widgets?`,
                      onConfirm: () => {
                        apply(removePage(draft, index));
                        setPageIndex(0);
                        setWidgetId(null);
                      },
                    });
                  }}
                >
                  <UI.remove size={16} aria-hidden="true" />
                </button>
              </div>
              {pages.length > PAGE_LIST_MAX ? (
                <select
                  className="usb-page-select"
                  aria-label="Page"
                  value={index}
                  onChange={(event) => selectPage(Number(event.target.value))}
                >
                  {pages.map((item, number) => (
                    <option key={`${number}-${item.name}`} value={number}>{item.name}</option>
                  ))}
                </select>
              ) : (
              <ol className="usb-page-list">
                {pages.map((item, number) => {
                  const dragged = pageDrag !== null && pageDrag.from === number;
                  const classes = ["usb-page-item"];
                  if (dragged) classes.push("dragging");
                  // The rows in the way move aside live, so the order is visible before the release.
                  const shift = pageDrag !== null ? rowShift(number, pageDrag.from, pageDrag.target, pageDrag.step) : 0;
                  const offset = dragged ? pageDrag.dy : shift;
                  return (
                    <li
                      key={`${number}-${item.name}`}
                      ref={(element) => { pageRowRefs.current[number] = element; }}
                      className={classes.join(" ")}
                      style={pageDrag !== null ? { transform: `translateY(${offset}px)`, transition: dragged ? "none" : "transform 0.15s" } : undefined}
                    >
                      <button
                        type="button"
                        className={number === index ? "usb-page-button active" : "usb-page-button"}
                        aria-pressed={number === index}
                        title="Drag to change the order"
                        onPointerDown={(event) => startPageDrag(event, number)}
                        onPointerMove={movePageDrag}
                        onPointerUp={endPageDrag}
                        onPointerCancel={endPageDrag}
                        onClick={() => {
                          if (suppressClick.current) {
                            suppressClick.current = false;
                            return;
                          }
                          selectPage(number);
                        }}
                      >
                        {item.name}
                      </button>
                    </li>
                  );
                })}
              </ol>
              )}
            </aside>

            <div className="usb-preview-column">
              <div className="usb-screen" ref={screenRef} style={drawStyle}>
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
              {dragging && dragging.message ? (
                <p className="usb-hint" role="status">{dragging.message}</p>
              ) : null}
              {/* Places every widget of this page automatically; Save keeps it. */}
              <div className="usb-row">
                <button
                  type="button"
                  className="usb-defaults"
                  disabled={saving || atDefaults}
                  onClick={() => {
                    // Puts every page, widget, layout and shortcut back to the defaults; Save keeps it.
                    setAsking({
                      text: "Reset every widget and its layout, the pages and the shortcuts to the defaults? Unsaved changes are lost.",
                      onConfirm: () => {
                        apply(useDefaults(draft, catalog));
                        setPageIndex(0);
                        setWidgetId(null);
                      },
                    });
                  }}
                >
                  Use defaults
                </button>
                <button
                  type="button"
                  className="usb-arrange"
                  disabled={saving || !page}
                  onClick={() => apply(arrangeAutomatically(draft, index, catalog))}
                >
                  <UI.widgets size={16} aria-hidden="true" />
                  Arrange automatically
                </button>
            <button
              type="button"
              className="action-apply"
              disabled={saving || errors.length > 0}
              onClick={() => {
                setAsking({
                  text: "Apply immediately the change on the USB Screen.",
                  onConfirm: () => onSave(draft),
                });
              }}
            >
              {saving ? "Applying..." : "Apply"}
            </button>
              </div>
            </div>

            <aside className="usb-panel" aria-label="Widgets">
              <h2 className="usb-heading">
                <UI.widgets size={16} aria-hidden="true" /> Widgets
                {/* How the widgets are chosen and changed, on demand, as on Pages. */}
                <span
                  className="usb-info"
                  role="img"
                  aria-label="Select a widget to change its options. Add, edit or remove the selected widget with the buttons below."
                  title="Select a widget to change its options. Add, edit or remove the selected widget with the buttons below."
                >
                  <UI.info size={14} aria-hidden="true" />
                </span>
              </h2>
              <div className="usb-action-pair">
                <button
                  type="button"
                  className="action action-add"
                  aria-label="Add widget"
                  title="Add widget"
                  disabled={saving || !page}
                  onClick={openAddWidget}
                >
                  <UI.add size={16} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="action action-edit"
                  aria-label="Edit widget"
                  title="Edit the options of the selected widget"
                  disabled={saving || !selected}
                  onClick={openOptionsEdit}
                >
                  <UI.edit size={16} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="action action-remove"
                  aria-label="Remove widget"
                  title="Remove the selected widget"
                  disabled={saving || !selected}
                  onClick={() => {
                    const name = listText(catalog, selected);
                    setAsking({
                      text: `Remove the widget "${name}" from this page?`,
                      onConfirm: () => {
                        apply(removeWidget(draft, index, selected.id));
                        setWidgetId(null);
                      },
                    });
                  }}
                >
                  <UI.remove size={16} aria-hidden="true" />
                </button>
              </div>
              {widgets.length > WIDGET_LIST_MAX ? (
                <select
                  className="usb-page-select"
                  aria-label="Widget"
                  value={selected ? selected.id : ""}
                  onChange={(event) => setWidgetId(event.target.value)}
                >
                  <option value="" disabled>Choose a widget</option>
                  {widgets.map((widget) => (
                    <option key={widget.id} value={widget.id}>{listText(catalog, widget)}</option>
                  ))}
                </select>
              ) : (
              <ul className="usb-widget-list">
                {widgets.map((widget) => {
                  // One icon per kind of widget; a kind without its own icon gets the generic one.
                  const WidgetIcon = WIDGET_ICONS[widget.type] || UI.widgets;
                  const name = listText(catalog, widget);
                  return (
                    <li key={widget.id} className="usb-widget-row">
                      <button
                        type="button"
                        className={selected && selected.id === widget.id ? "usb-widget-button active" : "usb-widget-button"}
                        aria-pressed={selected !== null && selected.id === widget.id}
                        onClick={() => setWidgetId(widget.id)}
                      >
                        <WidgetIcon size={14} aria-hidden="true" />
                        {name}
                      </button>
                    </li>
                  );
                })}
              </ul>
              )}

            </aside>
          </div>
        ) : (
          <section className="usb-panel usb-shortcuts" aria-label="Shortcuts">
            <h2 className="usb-heading">
              <UI.keyboard size={16} aria-hidden="true" /> Shortcuts
              {/* How a shortcut is written, and what the timer shortcuts do: on demand, as on Pages. */}
              <span
                className="usb-info"
                role="img"
                aria-label="A shortcut is modifiers and a key joined by +, for example ctrl+alt+right or ctrl+shift+f5 (modifiers: ctrl, alt, shift, win). It works whichever program has the focus, so pick a combination no other program uses. Leave a field empty for no shortcut. The timer shortcuts act on every timer; more and fewer minutes change the length of a countdown by one minute, until the daemon is restarted."
                title="A shortcut is modifiers and a key joined by +, for example ctrl+alt+right or ctrl+shift+f5 (modifiers: ctrl, alt, shift, win). It works whichever program has the focus, so pick a combination no other program uses. Leave a field empty for no shortcut. The timer shortcuts act on every timer; more and fewer minutes change the length of a countdown by one minute, until the daemon is restarted."
              >
                <UI.info size={14} aria-hidden="true" />
              </span>
            </h2>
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
                    onChange={(text) => applyLive(setHotkey(draft, entry.action, text))}
                  />
                ))}
                {group === "Pages" ? pages.map((item, number) => (
                  <ShortcutField
                    key={`page-${number}`}
                    label={`Go to page: ${item.name}`}
                    value={item.hotkey ?? ""}
                    catalog={catalog}
                    disabled={saving}
                    onChange={(text) => applyLive(setPageHotkey(draft, number, text))}
                  />
                )) : null}
              </div>
            ))}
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

      </div>

      {asking ? (
        <div className="confirm-overlay">
          <div className="confirm-box" role="alertdialog" aria-label="Confirm">
            <p>{asking.text}</p>
            <div className="confirm-actions">
              <button
                type="button"
                className="danger"
                onClick={() => {
                  const confirmed = asking.onConfirm;
                  setAsking(null);
                  confirmed();
                }}
              >
                Confirm
              </button>
              <button type="button" className="action-cancel" onClick={() => setAsking(null)}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}

      {addingWidget ? (
        <div className="confirm-overlay">
          <div
            className="confirm-box usb-popup"
            role="alertdialog"
            aria-label="Add a widget"
            onKeyDown={(event) => { if (event.key === "Escape") setAddingWidget(false); }}
          >
            <form onSubmit={submitAddWidget}>
              <div className="usb-stack usb-options">
                <label className="usb-field">
                  Kind of widget
                  <select autoFocus value={addDraft.kind} onChange={(event) => chooseAddKind(event.target.value)}>
                    {catalog.widgets.map((kind) => (
                      <option key={kind.name} value={kind.name}>{kind.label}</option>
                    ))}
                  </select>
                </label>
                {(kindOf(catalog, addDraft.kind)?.options || []).map((option) => (
                  <OptionField
                    key={option.name}
                    option={option}
                    value={addDraft.options[option.name]}
                    disabled={saving}
                    id={`usb-add-${option.name}`}
                    listId="usb-timezones-add"
                    onChange={(next) => setAddDraft({ ...addDraft, options: { ...addDraft.options, [option.name]: next } })}
                  />
                ))}
                <datalist id="usb-timezones-add">
                  {zones.map((zone) => <option key={zone} value={zone} />)}
                </datalist>
              </div>
              {addError ? <p className="usb-problem" role="alert">{addError}</p> : null}
              <div className="confirm-actions">
                <button type="submit" className="action-apply">Add</button>
                <button type="button" className="action-cancel" onClick={() => setAddingWidget(false)}>Cancel</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
      {optionsEdit ? (
        <div className="confirm-overlay">
          <div
            className="confirm-box usb-popup"
            role="alertdialog"
            aria-label="Options of the widget"
            onKeyDown={(event) => { if (event.key === "Escape") setOptionsEdit(null); }}
          >
            <form onSubmit={submitOptionsEdit}>
              <h3 className="usb-popup-title">{edited ? listText(catalog, edited) : "Options"}</h3>
              <div className="usb-stack usb-options">
                {(kindOf(catalog, edited?.type)?.options || []).map((option) => (
                  <OptionField
                    key={option.name}
                    option={option}
                    value={optionsEdit.options[option.name]}
                    disabled={saving}
                    id={`usb-edit-${option.name}`}
                    listId="usb-timezones-edit"
                    onChange={(next) => setOptionsEdit({ ...optionsEdit, options: { ...optionsEdit.options, [option.name]: next }, error: "" })}
                  />
                ))}
                {edited?.type === "weather" ? (
                  <p className="usb-hint">Empty latitude and longitude: the city is looked up by name.</p>
                ) : null}
                <datalist id="usb-timezones-edit">
                  {zones.map((zone) => <option key={zone} value={zone} />)}
                </datalist>
              </div>
              {optionsEdit.error ? <p className="usb-problem" role="alert">{optionsEdit.error}</p> : null}
              <div className="confirm-actions">
                <button type="submit" className="action-apply">Save</button>
                <button type="button" className="action-cancel" onClick={() => setOptionsEdit(null)}>Cancel</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
      {popup ? (
        <div className="confirm-overlay">
          <div
            className="confirm-box usb-popup"
            role="alertdialog"
            aria-label={popup.mode === "add" ? "Add a page" : "Edit the page name"}
            onKeyDown={(event) => { if (event.key === "Escape") setPopup(null); }}
          >
            <form onSubmit={submitPopup}>
              <div className="usb-stack">
                <label>
                  {popup.mode === "add" ? "Name of the new page" : "Name of the page"}
                  <input
                    autoFocus
                    value={popup.text}
                    maxLength={60}
                    onChange={(event) => setPopup({ ...popup, text: event.target.value, error: "" })}
                  />
                </label>
              </div>
              {popup.error ? <p className="usb-problem" role="alert">{popup.error}</p> : null}
              <div className="confirm-actions">
                <button type="submit" className={popup.mode === "add" ? "primary" : "action-apply"}>{popup.mode === "add" ? "Add" : "Save"}</button>
                <button type="button" className="action-cancel" onClick={() => setPopup(null)}>Cancel</button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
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

// One option of a widget, as the options panel and the add popup show it: a yes-or-no option is
// a check box, the others are fields, with the problem shown beside them.
function OptionField({ option, value, disabled, id, listId, onChange }) {
  if (option.kind === "bool") {
    return (
      <label className="usb-check">
        <input type="checkbox" checked={value === true} disabled={disabled} onChange={(event) => onChange(event.target.checked)} />
        {option.label}
      </label>
    );
  }
  const problem = optionError(option, value);
  return (
    <label className="usb-field">
      <span className="usb-field-label">{option.label}</span>
      {option.kind === "choice" ? (
        <select id={id} value={String(value)} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
          {option.choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
        </select>
      ) : option.kind === "int" ? (
        <input id={id} type="number" min={option.minimum} max={option.maximum} value={String(value ?? "")} disabled={disabled} onChange={(event) => onChange(event.target.value)} />
      ) : option.kind === "timezone" ? (
        <input id={id} list={listId} value={String(value ?? "")} disabled={disabled} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <input id={id} value={String(value ?? "")} disabled={disabled} onChange={(event) => onChange(event.target.value)} />
      )}
      {problem ? <span className="usb-problem">{problem}</span> : null}
    </label>
  );
}
