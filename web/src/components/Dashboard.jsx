import { useEffect, useMemo, useRef, useState } from "react";
import { Responsive, WidthProvider } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import "../dashboard.css";
import {
  BREAKPOINTS,
  COLUMNS,
  REMOVE_ZONE_HEIGHT,
  ROW_HEIGHT,
  inRemoveZone,
  isBeyondRight,
  placeDisplays,
  pointerX,
  pointerY,
  sizeOf,
  stackedLayout,
  toStored,
} from "../layouts.js";
import {
  PAGES_MAX,
  addDisplay,
  applyDisplayOptions,
  addPage,
  displayPageOf,
  displaysOnPage,
  forgetPosition,
  pageCountOf,
  setDisplayPage,
  setPageLayout,
  trimEmptyLastPage,
} from "../settings.js";
import { newDisplay, titleOf } from "../displays.js";
import { fieldsOf, isEditable, optionProblem, optionsFrom } from "../displayFields.js";
import OptionFields from "./OptionFields.jsx";
import { GRID_MARGIN, roomAtEnd, visibleRows } from "../pageRoom.js";
import { clampPage } from "../pages.js";
import MetricDisplay from "./MetricDisplay.jsx";
import Editor from "./Editor.jsx";
import PageCarousel from "./PageCarousel.jsx";
import { FeedDisplay, ForecastDisplay, WeatherDisplay } from "./DataDisplays.jsx";
import { EmptyState } from "./Card.jsx";
import {
  AudioDisplay,
  DriveDisplay,
  GraphicsDisplay,
  MemoryDisplay,
  NetworkDisplay,
  ProcessesDisplay,
  ProcessorDisplay,
} from "./HardwareDisplays.jsx";
import { UI } from "../icons.js";

const ResponsiveGrid = WidthProvider(Responsive);

// The grid's items use the displays' identifiers as keys (react-grid-layout's "i").
function toItems(placed) {
  return placed.map((item) => ({ ...item, i: item.id, minW: 1, minH: 2 }));
}

// Whether the screen is narrower than a tablet: there the grid is stacked and fixed.
function useNarrow() {
  const query = "(max-width: 599px)";
  const [narrow, setNarrow] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setNarrow(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return narrow;
}

// The card of one display, whatever it shows.
function renderDisplay(display, { snapshot, web }) {
  if (display.kind === "metric") {
    return <MetricDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "feed") {
    return <FeedDisplay display={display} feeds={web.feeds} />;
  }
  if (display.kind === "weather") {
    return <WeatherDisplay display={display} places={web.places} />;
  }
  if (display.kind === "processor") {
    return <ProcessorDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "graphics") {
    return <GraphicsDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "memory") {
    return <MemoryDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "drive") {
    return <DriveDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "network") {
    return <NetworkDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "audio") {
    return <AudioDisplay display={display} snapshot={snapshot} />;
  }
  if (display.kind === "processes") {
    return <ProcessesDisplay display={display} snapshot={snapshot} />;
  }
  return <ForecastDisplay display={display} places={web.places} />;
}

// A touch or a mouse press on the page selector or the edit button must not start a drag of the card.
function stopPress(event) {
  event.stopPropagation();
}

// The edit panel of one display: the options of that display only (its kind and page stay as they
// are). It opens with the current options; Save applies them and closes, Cancel closes.
function EditPanel({ web, display, onSave, onClose }) {
  const [fields, setFields] = useState(() => fieldsOf(display.kind, display.options));
  const [message, setMessage] = useState("");

  function change(patch) {
    setFields((current) => ({ ...current, ...patch }));
  }

  async function save(event) {
    event.preventDefault();
    const problem = optionProblem(display.kind, fields);
    if (problem) return setMessage(problem);
    const applied = applyDisplayOptions(web, display.id, optionsFrom(display.kind, fields));
    if (applied.error) return setMessage(applied.error);
    // The panel closes only when the page is saved; a refused save keeps it open with the message.
    const saved = await onSave(applied.web);
    if (saved !== false) onClose();
  }

  const title = titleOf(display);
  return (
    <aside className="add-panel edit-panel" aria-label={`Edit ${title}`}>
      <div className="add-panel-head">
        <span>Edit {title}</span>
      </div>
      <form className="add-form editor-form" onSubmit={save}>
        <OptionFields kind={display.kind} web={web} fields={fields} onChange={change} />
        <div className="edit-actions">
          <button type="submit" className="primary">Save</button>
          <button type="button" className="ghost" onClick={onClose}>Cancel</button>
        </div>
        {message ? <p className="notice" role="status">{message}</p> : null}
      </form>
    </aside>
  );
}

// The dashboard: the displays on pages, each page a grid that the user moves and resizes
// when the layout is unlocked. The positions and the pages are saved through onSave(web)
// when a gesture ends. Dragging a display up to the zone at the top of the screen removes
// it, after a confirmation. On a phone the displays are stacked in order and cannot be
// moved, so they cannot be removed there either.
export default function Dashboard({ web, snapshot, onSave, onRemove, locked }) {
  const narrow = useNarrow();
  const unlocked = !locked;
  const pageCount = pageCountOf(web);
  // Whether a display is being dragged, and whether its pointer is over the removal zone.
  const [dragging, setDragging] = useState(false);
  const [overZone, setOverZone] = useState(false);
  // Whether the pointer is beyond the right edge of the visible pages: a release there makes a new page.
  const [overRight, setOverRight] = useState(false);
  // The visible area of the pages, measured for the edge test.
  const frame = useRef(null);
  // The display dropped on the zone, waiting for the user's confirmation.
  const [pending, setPending] = useState(null);
  // Changing it rebuilds the grids, which puts a display back where it was after a cancel.
  const [gridKey, setGridKey] = useState(0);
  // The result of the last page change that was refused, shown in the top bar.
  const [message, setMessage] = useState("");
  // The page index is kept raw and clamped at each render: a removed page cannot leave it out
  // of range, and no effect writes it back (a page being added is not counted until it is saved).
  const [pageIndex, setPageIndex] = useState(0);
  const current = clampPage(pageIndex, pageCount);
  // The page the embedded add form is for, or null while the form is closed.
  const [panelPage, setPanelPage] = useState(null);
  // The display whose edit panel is open, or null. Only one panel (add or edit) is open at a time.
  const [editingId, setEditingId] = useState(null);
  // The top bar, measured for the room below the widgets when the grid is not shown.
  const bar = useRef(null);

  // One set of layouts per page: each page lays out only its own displays.
  const pageLayouts = useMemo(() => Array.from({ length: pageCount }, (_, page) => {
    const displays = displaysOnPage(web, page);
    return {
      desktop: toItems(placeDisplays(displays, web.layouts.desktop, COLUMNS.desktop)),
      tablet: toItems(placeDisplays(displays, web.layouts.tablet, COLUMNS.tablet)),
      phone: toItems(stackedLayout(displays)),
    };
  }), [web, pageCount]);

  // The layout of this device's screen: the one whose positions are saved.
  function currentBreakpoint() {
    return narrow ? "phone" : window.innerWidth >= BREAKPOINTS.desktop ? "desktop" : "tablet";
  }

  // Called once a move or a resize is finished: the new positions of this page are saved,
  // unless it is the phone's stacked layout (which is never stored).
  function finish(layout) {
    const name = currentBreakpoint();
    if (name === "phone") return;
    const stored = toStored(layout.map((item) => ({ id: item.i, x: item.x, y: item.y, w: item.w, h: item.h })));
    onSave(setPageLayout(web, name, stored));
  }

  // A new page can be made by dragging a display beyond the visible right edge (while there is
  // room for one more page).
  function beyondFrame(event) {
    const right = frame.current ? frame.current.getBoundingClientRect().right : Infinity;
    return unlocked && pageCount < PAGES_MAX && isBeyondRight(pointerX(event), right);
  }

  function drag(layout, oldItem, newItem, placeholder, event) {
    setDragging(true);
    setOverZone(inRemoveZone(pointerY(event), REMOVE_ZONE_HEIGHT));
    setOverRight(beyondFrame(event));
  }

  // The display goes to a new page, placed by the grid in free room there; the other displays
  // of this page keep their places.
  function moveToNewPage(id, layout) {
    const added = addPage(web);
    if (added.error) return apply(added);
    const target = pageCountOf(added.web) - 1;
    const moved = setDisplayPage(forgetPosition(added.web, id), id, target);
    if (moved.error) return apply(moved);
    const name = currentBreakpoint();
    const stored = toStored(layout.filter((item) => item.i !== id)
      .map((item) => ({ id: item.i, x: item.x, y: item.y, w: item.w, h: item.h })));
    return onSave(name === "phone" ? moved.web : setPageLayout(moved.web, name, stored));
  }

  // A display released on the top zone is not moved: it waits for the confirmation instead.
  // Released beyond the right edge, it moves to a new page.
  function drop(layout, oldItem, newItem, placeholder, event) {
    setDragging(false);
    setOverZone(false);
    setOverRight(false);
    if (inRemoveZone(pointerY(event), REMOVE_ZONE_HEIGHT)) {
      setPending(newItem.i);
      return;
    }
    if (beyondFrame(event)) {
      moveToNewPage(newItem.i, layout);
      return;
    }
    finish(layout);
  }

  function cancelRemoval() {
    setPending(null);
    setGridKey((value) => value + 1);
  }

  function confirmRemoval() {
    const id = pending;
    setPending(null);
    onRemove(id);
  }

  // A page change either saves the new document or shows why it was refused.
  function apply(result) {
    if (result.error) {
      setMessage(result.error);
      return;
    }
    setMessage("");
    onSave(result.web);
  }

  // Moving a display off the last page may leave that page empty: it is then removed too.
  function movePage(id, page) {
    const moved = setDisplayPage(web, id, page);
    if (moved.error) return apply(moved);
    return apply({ web: trimEmptyLastPage(moved.web) });
  }

  // The pixels from the top of the window to the first grid row: the grid's top when it is
  // shown, else the bottom of the top bar (an empty dashboard has no grid yet).
  function topOffset() {
    if (frame.current) return frame.current.getBoundingClientRect().top;
    if (bar.current) return bar.current.getBoundingClientRect().bottom;
    return 0;
  }

  // "Add widget": a processor goes at the bottom of the current page when the window shows room
  // for it there. Otherwise the view moves to the next page (a new page is made first if this is
  // the last one and there is room for another), and the add form opens for that page. The form
  // opens only after the new page is saved, so that it is offered the page the document holds.
  async function addWidget() {
    setEditingId(null);
    const name = currentBreakpoint();
    const cols = COLUMNS[name];
    const items = pageLayouts[current] ? pageLayouts[current][name] : [];
    const rows = visibleRows(window.innerHeight, topOffset(), ROW_HEIGHT + GRID_MARGIN);
    const size = sizeOf(newDisplay("processor", {}));
    const spot = roomAtEnd(items, { w: Math.min(size.w, cols), h: size.h }, { rows, cols });
    if (spot) {
      const added = addDisplay(web, newDisplay("processor", {}), current);
      const id = added.displays[added.displays.length - 1].id;
      // The phone stacks its displays and never stores their positions.
      const next = name === "phone"
        ? added
        : setPageLayout(added, name, [{ id, x: spot.x, y: spot.y, w: spot.w, h: spot.h }]);
      setMessage("");
      onSave(next);
      return;
    }
    let target;
    if (current < pageCount - 1) {
      target = current + 1;
    } else if (pageCount < PAGES_MAX) {
      const grown = addPage(web);
      if (grown.error) {
        setMessage(grown.error);
        return;
      }
      const saved = await onSave(grown.web);
      if (saved === false) return;
      target = current + 1;
    } else {
      setMessage("No room left on the last page.");
      return;
    }
    setMessage("");
    setPageIndex(target);
    setPanelPage(target);
  }

  const pendingDisplay = pending === null ? null : web.displays.find((display) => display.id === pending);
  const editing = unlocked && !narrow;
  // The edit panel is shown only while the layout is unlocked on a wide screen, for a display that
  // still exists.
  const editTarget = editing && editingId !== null ? web.displays.find((display) => display.id === editingId) : undefined;

  function openEdit(id) {
    setPanelPage(null);
    setEditingId(id);
  }

  const topBar = (
    <div className="dashboard-bar" ref={bar}>
      {unlocked ? (
        <button type="button" className="add-widget" onClick={addWidget}>
          <UI.add size={14} aria-hidden="true" />
          Add widget
        </button>
      ) : null}
      {message ? <p className="notice dashboard-message" role="status">{message}</p> : null}
    </div>
  );

  // The add form for the page the view moved to, in a panel that does not block the page.
  // Saving a widget closes it.
  const panel = panelPage === null ? null : (
    <aside className="add-panel" aria-label="Add a widget">
      <div className="add-panel-head">
        <span>Add a widget</span>
        <button type="button" className="ghost add-panel-close" aria-label="Close" onClick={() => setPanelPage(null)}>
          <UI.remove size={14} aria-hidden="true" />
        </button>
      </div>
      <Editor
        key={panelPage}
        web={web}
        embedded
        initialPage={panelPage}
        onChange={onSave}
        onDone={() => setPanelPage(null)}
      />
    </aside>
  );

  if (web.displays.length === 0) {
    return (
      <>
        {topBar}
        {panel}
        <EmptyState icon={UI.empty} title="No display yet">
          Open Displays to add the first one.
        </EmptyState>
      </>
    );
  }

  const pages = pageLayouts.map((layouts, page) => (
    <ResponsiveGrid
      key={`${page}-${gridKey}`}
      className="grid"
      breakpoints={BREAKPOINTS}
      cols={COLUMNS}
      layouts={layouts}
      rowHeight={ROW_HEIGHT}
      margin={[GRID_MARGIN, GRID_MARGIN]}
      containerPadding={[0, 0]}
      isDraggable={!narrow && unlocked}
      isResizable={!narrow && unlocked}
      draggableCancel=".page-picker, .edit-button"
      onDragStart={() => setDragging(true)}
      onDrag={drag}
      onDragStop={drop}
      onResizeStop={finish}
    >
      {displaysOnPage(web, page).map((display) => (
        <div key={display.id} className={editing && isEditable(display.kind) ? "grid-cell editable" : "grid-cell"}>
          {editing && isEditable(display.kind) ? (
            <button
              type="button"
              className="edit-button"
              aria-label={`Edit ${titleOf(display)}`}
              title="Edit"
              onMouseDown={stopPress}
              onTouchStart={stopPress}
              onClick={() => openEdit(display.id)}
            >
              <UI.edit size={14} aria-hidden="true" />
            </button>
          ) : null}
          {unlocked ? (
            <select
              className="page-picker"
              aria-label={`Page of ${titleOf(display)}`}
              value={displayPageOf(display)}
              onChange={(event) => movePage(display.id, Number(event.target.value))}
              onMouseDown={stopPress}
              onTouchStart={stopPress}
            >
              {Array.from({ length: pageCount }, (_, target) => (
                <option key={target} value={target}>Page {target + 1}</option>
              ))}
            </select>
          ) : null}
          {renderDisplay(display, { snapshot, web })}
        </div>
      ))}
    </ResponsiveGrid>
  ));

  return (
    <>
      {topBar}
      {panel}
      {editTarget ? (
        <EditPanel
          key={editTarget.id}
          web={web}
          display={editTarget}
          onSave={onSave}
          onClose={() => setEditingId(null)}
        />
      ) : null}

      {dragging ? (
        <div className={overZone || overRight ? "remove-zone over" : "remove-zone"} aria-hidden="true">
          <UI.remove size={18} strokeWidth={2} />
          <span>{overZone ? "Release to remove" : overRight ? "Release for a new page" : "Drag here to remove"}</span>
        </div>
      ) : null}

      <div ref={frame}>
        <PageCarousel
          pages={pages}
          editing={editing}
          dragging={dragging}
          page={current}
          onPageChange={setPageIndex}
        />
      </div>

      {pendingDisplay ? (
        <div className="confirm-overlay">
          <div className="confirm-box" role="alertdialog" aria-label="Confirm removal">
            <p>Remove <strong>{titleOf(pendingDisplay)}</strong> from the dashboard?</p>
            <div className="confirm-actions">
              <button type="button" className="danger" onClick={confirmRemoval}>Remove</button>
              <button type="button" className="ghost" onClick={cancelRemoval}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
