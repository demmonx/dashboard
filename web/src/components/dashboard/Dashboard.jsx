import { useEffect, useRef, useState } from "react";
import { Responsive, WidthProvider } from "react-grid-layout";
import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";
import "../../styles/dashboard.css";
import {
  BREAKPOINTS,
  COLUMNS,
  REMOVE_ZONE_HEIGHT,
  ROW_HEIGHT,
  cellAt,
  edgeDirection,
  inRemoveZone,
  isBeyondRight,
  placeDisplays,
  pointerX,
  pointerY,
  sizeOf,
  stackedLayout,
  toStored,
  withPlacement,
} from "../../lib/layouts.js";
import {
  PAGES_MAX,
  addDisplay,
  applyDisplayOptions,
  addPage,
  displaysOnPage,
  forgetPosition,
  pageCountOf,
  setDisplayPage,
  setPageLayout,
  trimEmptyLastPage,
} from "../../lib/settings.js";
import { newDisplay, titleOf } from "../../lib/displays.js";
import { fieldsOf, isEditable, optionProblem, optionsFrom } from "../../lib/displayFields.js";
import OptionFields from "../common/OptionFields.jsx";
import { GRID_MARGIN, roomOnPage, visibleRows } from "../../lib/pageRoom.js";
import { clampPage } from "../../lib/pages.js";
import MetricDisplay from "./MetricDisplay.jsx";
import Editor from "./Editor.jsx";
import PageCarousel, { PageControls, useSwipe } from "./PageCarousel.jsx";
import { FeedDisplay, ForecastDisplay, WeatherDisplay } from "./DataDisplays.jsx";
import { EmptyState } from "../common/Card.jsx";
import {
  AudioDisplay,
  DriveDisplay,
  GraphicsDisplay,
  MemoryDisplay,
  NetworkDisplay,
  ProcessesDisplay,
  ProcessorDisplay,
} from "./HardwareDisplays.jsx";
import { UI } from "../../lib/icons.js";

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

// A touch or a mouse press on the edit button must not start a drag of the card.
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
          <button type="submit" className="action-apply">Save</button>
          <button type="button" className="action-cancel" onClick={onClose}>Cancel</button>
        </div>
        {message ? <p className="notice" role="status">{message}</p> : null}
      </form>
    </aside>
  );
}

// How the dashboard works while it is unlocked: shown as a tooltip beside Add widget.
const HOW_IT_WORKS = "Drag a display to move it. Drag it to the left or right edge to carry it to the next "
  + "page, and release it there. Drag it to the top of the screen to remove it. Pull its corner to resize it. "
  + "The pencil changes its options.";
// The width, in pixels, of the edge strips that turn the page, and the time before each turn.
const EDGE_WIDTH = 48;
const FLIP_MS = 300;
// The pointer must move this far before a press becomes a drag: a click on a card stays a click.
const DRAG_START_PIXELS = 4;

// The dashboard: the displays on pages, each page a grid that the user moves and resizes
// when the layout is unlocked. A display is carried with the pointer: the grid lays the others out
// around it, and at the left or right edge the page turns so that it can be dropped on the next one.
// The positions and the pages are saved through onSave(web) when a gesture ends. Dragging a display
// up to the zone at the top of the screen removes it, after a confirmation. On a phone the displays
// are stacked in order and cannot be moved, so they cannot be removed there either.
export default function Dashboard({ web, snapshot, onSave, onRemove, locked }) {
  const narrow = useNarrow();
  const unlocked = !locked;
  // Displays can be moved and resized only on a wide screen while the layout is unlocked.
  const movable = unlocked && !narrow;
  const pageCount = pageCountOf(web);
  // Whether a display is being dragged, and whether the pointer is over the removal zone.
  const [dragging, setDragging] = useState(false);
  const [overZone, setOverZone] = useState(false);
  // Whether the pointer is beyond the right edge of the visible pages: a release there makes a new page.
  const [overRight, setOverRight] = useState(false);
  // The visible area of the pages, measured for the edge tests.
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
  // The timer reads the current page and the page count between two renders, so it keeps them in refs.
  const pageRef = useRef(current);
  pageRef.current = current;
  const countRef = useRef(pageCount);
  countRef.current = pageCount;
  // The page the embedded add form is for, or null while the form is closed.
  const [panelPage, setPanelPage] = useState(null);
  // The display whose edit panel is open, or null. Only one panel (add or edit) is open at a time.
  const [editingId, setEditingId] = useState(null);
  // The top bar, measured for the room below the widgets when the grid is not shown.
  const bar = useRef(null);
  // The display the pointer carries: its id, its cell on the page shown and its size. Null when none.
  const [drag, setDrag] = useState(null);
  // The same details, read at once by the pointer handlers (the state only redraws).
  const dragRef = useRef(null);
  // The layout of the page shown, as the grid lays it out. A drop saves it.
  const layoutRef = useRef([]);
  // The timer that turns the page while the pointer rests at an edge, and that edge's direction.
  const flipTimer = useRef(null);
  const flipDir = useRef(0);
  useEffect(() => () => stopFlip(), []);
  // A swipe turns the pages on a wide screen too, from anywhere but a card.
  const swipe = useSwipe({ count: pageCount, current, go: setPageIndex, editing: movable, dragging });

  const breakpoint = currentBreakpoint();
  // The displays as they are drawn: a carried display sits on the page shown, so that it follows the
  // page when the pointer takes it across an edge.
  const shown = drag ? (setDisplayPage(web, drag.id, current).web || web) : web;

  // One set of layouts per page: each page lays out only its own displays. The carried display takes
  // the cell the pointer gives it on the page shown; the grid moves the others aside.
  const pageLayouts = Array.from({ length: pageCount }, (_, page) => {
    const displays = displaysOnPage(shown, page);
    const placeOn = (stored, name) => (drag && page === current && name === breakpoint ? withPlacement(stored, drag) : stored);
    return {
      desktop: toItems(placeDisplays(displays, placeOn(shown.layouts.desktop, "desktop"), COLUMNS.desktop)),
      tablet: toItems(placeDisplays(displays, placeOn(shown.layouts.tablet, "tablet"), COLUMNS.tablet)),
      phone: toItems(stackedLayout(displays)),
    };
  });

  // The layout of this device's screen: the one whose positions are saved.
  function currentBreakpoint() {
    return narrow ? "phone" : window.innerWidth >= BREAKPOINTS.desktop ? "desktop" : "tablet";
  }

  // Called once a resize is finished, or a drop: the new positions of this page are saved, against
  // the document `base` (the page the display now belongs to). Not stored on the phone's stacked layout.
  function finish(layout, base = web) {
    const name = currentBreakpoint();
    if (name === "phone") return;
    const stored = toStored(layout.map((item) => ({ id: item.i, x: item.x, y: item.y, w: item.w, h: item.h })));
    onSave(setPageLayout(base, name, stored));
  }

  // A new page can be made by carrying a display beyond the visible right edge (while there is
  // room for one more page).
  function beyondFrame(event) {
    const right = frame.current ? frame.current.getBoundingClientRect().right : Infinity;
    // Only the last page makes a new one: on the others, the edge turns the page instead.
    return unlocked && current === pageCount - 1 && pageCount < PAGES_MAX && isBeyondRight(pointerX(event), right);
  }

  // The page turns while the pointer rests at an edge: once per FLIP_MS, and it stops at the first or
  // the last page, or when the pointer leaves the edge.
  function stopFlip() {
    clearInterval(flipTimer.current);
    flipTimer.current = null;
    flipDir.current = 0;
  }

  function flipPage(dir) {
    const next = pageRef.current + dir;
    if (next < 0 || next >= countRef.current) {
      stopFlip();
      return;
    }
    pageRef.current = next;
    setPageIndex(next);
  }

  function watchEdge(event) {
    const rect = frame.current ? frame.current.getBoundingClientRect() : null;
    const dir = rect ? edgeDirection(pointerX(event), rect.left, rect.right, EDGE_WIDTH) : 0;
    if (dir === flipDir.current) return;
    stopFlip();
    if (dir === 0) return;
    flipDir.current = dir;
    flipTimer.current = setInterval(() => flipPage(dir), FLIP_MS);
  }

  // The display goes to a new page, placed by the grid in free room there; the other displays
  // of this page keep their places. `base` is the document with the display on its page already.
  function moveToNewPage(id, layout, base = web) {
    const added = addPage(base);
    if (added.error) return apply(added);
    const target = pageCountOf(added.web) - 1;
    const moved = setDisplayPage(forgetPosition(added.web, id), id, target);
    if (moved.error) return apply(moved);
    const name = currentBreakpoint();
    const stored = toStored(layout.filter((item) => item.i !== id)
      .map((item) => ({ id: item.i, x: item.x, y: item.y, w: item.w, h: item.h })));
    return onSave(name === "phone" ? moved.web : setPageLayout(moved.web, name, stored));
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

  // The pixels from the top of the window to the first grid row: the grid's top when it is
  // shown, else the bottom of the top bar (an empty dashboard has no grid yet).
  function topOffset() {
    if (frame.current) return frame.current.getBoundingClientRect().top;
    if (bar.current) return bar.current.getBoundingClientRect().bottom;
    return 0;
  }

  // "Add widget": a processor goes in the first free spot of the current page that the window
  // shows (a gap above the others counts). Otherwise the view moves to the next page (a new page
  // is made first if this is the last one and there is room for another), and the add form opens
  // for that page. The form opens only after the new page is saved, so that it is offered the
  // page the document holds.
  async function addWidget() {
    setEditingId(null);
    const name = currentBreakpoint();
    const cols = COLUMNS[name];
    const items = pageLayouts[current] ? pageLayouts[current][name] : [];
    const rows = visibleRows(window.innerHeight, topOffset(), ROW_HEIGHT + GRID_MARGIN);
    const size = sizeOf(newDisplay("processor", {}));
    const spot = roomOnPage(items, { w: Math.min(size.w, cols), h: size.h }, { rows, cols });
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

  // The cell under the pointer on the page shown, with the grab point of the display kept under the
  // pointer, and the display kept inside the grid's columns.
  function cellUnder(event, carried) {
    const grid = frame.current ? frame.current.getBoundingClientRect() : null;
    if (!grid) return null;
    const columns = COLUMNS[breakpoint];
    const cell = cellAt(event.clientX - grid.left - carried.offsetX, event.clientY - grid.top - carried.offsetY, {
      gridWidth: grid.width,
      columns,
      margin: GRID_MARGIN,
      rowStep: ROW_HEIGHT + GRID_MARGIN,
    });
    return { x: Math.min(cell.x, columns - carried.w), y: cell.y };
  }

  // A press on a card starts a drag of it, unless it is on a control (the edit button, a resize corner).
  function onCellPointerDown(event, display) {
    if (!movable || event.button !== 0) return;
    if (event.target.closest("button, select, input, textarea, a, .react-resizable-handle")) return;
    const item = pageLayouts[current][breakpoint].find((entry) => entry.i === display.id);
    if (!item) return;
    const rect = event.currentTarget.getBoundingClientRect();
    dragRef.current = {
      id: display.id,
      from: current,
      x: item.x,
      y: item.y,
      w: item.w,
      h: item.h,
      offsetX: event.clientX - rect.left,
      offsetY: event.clientY - rect.top,
      startX: event.clientX,
      startY: event.clientY,
      active: false,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function onCellPointerMove(event) {
    const carried = dragRef.current;
    if (!carried) return;
    if (!carried.active) {
      if (Math.hypot(event.clientX - carried.startX, event.clientY - carried.startY) < DRAG_START_PIXELS) return;
      carried.active = true;
      setDragging(true);
    }
    const spot = cellUnder(event, carried);
    if (spot) {
      carried.x = spot.x;
      carried.y = spot.y;
    }
    setDrag({ id: carried.id, x: carried.x, y: carried.y, w: carried.w, h: carried.h });
    setOverZone(inRemoveZone(pointerY(event), REMOVE_ZONE_HEIGHT));
    setOverRight(beyondFrame(event));
    watchEdge(event);
  }

  function onCellPointerUp(event) {
    const carried = dragRef.current;
    dragRef.current = null;
    if (carried && carried.active) endDrag(carried, event, false);
  }

  function onCellPointerCancel(event) {
    const carried = dragRef.current;
    dragRef.current = null;
    if (carried && carried.active) endDrag(carried, event, true);
  }

  // The end of a drag: the display is saved where it was dropped, on the page the view shows. On the
  // removal zone it waits for the confirmation, and it goes back to its own page while it waits.
  function endDrag(carried, event, cancelled) {
    stopFlip();
    setDrag(null);
    setDragging(false);
    setOverZone(false);
    setOverRight(false);
    const backToOrigin = () => {
      if (carried.from !== current) setPageIndex(carried.from);
    };
    if (cancelled) {
      backToOrigin();
      return;
    }
    if (inRemoveZone(pointerY(event), REMOVE_ZONE_HEIGHT)) {
      backToOrigin();
      setPending(carried.id);
      return;
    }
    // Dropped on another page than the one it came from: it joins this page, and the page it left
    // is trimmed if that was its last display.
    const base = carried.from === current
      ? web
      : trimEmptyLastPage(setDisplayPage(web, carried.id, current).web);
    if (beyondFrame(event)) {
      moveToNewPage(carried.id, layoutRef.current, base);
      return;
    }
    finish(layoutRef.current, base);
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
      {unlocked ? (
        <span className="dashboard-info" role="img" tabIndex={0} aria-label={HOW_IT_WORKS} title={HOW_IT_WORKS}>
          <UI.info size={14} aria-hidden="true" />
        </span>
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

  // The grid of one page. Its cards are moved by the pointer handlers above, not by the grid, so
  // that a carried card can cross to the next page; the grid only lays them out and resizes them.
  function gridOf(page, key) {
    return (
      <ResponsiveGrid
        key={key}
        className="grid"
        breakpoints={BREAKPOINTS}
        cols={COLUMNS}
        layouts={pageLayouts[page]}
        rowHeight={ROW_HEIGHT}
        margin={[GRID_MARGIN, GRID_MARGIN]}
        containerPadding={[0, 0]}
        isDraggable={false}
        isResizable={movable}
        onLayoutChange={(layout) => {
          if (page === current) layoutRef.current = layout;
        }}
        onResizeStop={(layout) => finish(layout)}
      >
        {displaysOnPage(shown, page).map((display) => {
          const classes = ["grid-cell"];
          if (editing && isEditable(display.kind)) classes.push("editable");
          if (movable) classes.push("movable");
          if (drag && drag.id === display.id) classes.push("carried");
          return (
            <div
              key={display.id}
              className={classes.join(" ")}
              onPointerDown={(event) => onCellPointerDown(event, display)}
              onPointerMove={onCellPointerMove}
              onPointerUp={onCellPointerUp}
              onPointerCancel={onCellPointerCancel}
            >
              {editing && isEditable(display.kind) ? (
                <button
                  type="button"
                  className="edit-button action action-edit"
                  aria-label={`Edit ${titleOf(display)}`}
                  title="Edit"
                  onMouseDown={stopPress}
                  onTouchStart={stopPress}
                  onClick={() => openEdit(display.id)}
                >
                  <UI.edit size={14} aria-hidden="true" />
                </button>
              ) : null}
              {renderDisplay(display, { snapshot, web })}
            </div>
          );
        })}
      </ResponsiveGrid>
    );
  }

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

      {narrow ? (
        <div ref={frame}>
          <PageCarousel
            pages={pageLayouts.map((_, page) => gridOf(page, `${page}-${gridKey}`))}
            editing={editing}
            dragging={dragging}
            page={current}
            onPageChange={setPageIndex}
          />
        </div>
      ) : (
        <div ref={frame} className="carousel" onTouchStart={swipe.onTouchStart} onTouchEnd={swipe.onTouchEnd}>
          {gridOf(current, `grid-${gridKey}`)}
          <PageControls current={current} count={pageCount} onGo={setPageIndex} />
        </div>
      )}

      {pendingDisplay ? (
        <div className="confirm-overlay">
          <div className="confirm-box" role="alertdialog" aria-label="Confirm removal">
            <p>Remove <strong>{titleOf(pendingDisplay)}</strong> from the dashboard?</p>
            <div className="confirm-actions">
              <button type="button" className="danger" onClick={confirmRemoval}>Remove</button>
              <button type="button" className="action-cancel" onClick={cancelRemoval}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
