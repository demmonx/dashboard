import { useRef, useState } from "react";
import { clampPage, swipeDirection } from "../../lib/pages.js";
import { UI } from "../../lib/icons.js";

// The swipe of a finger that turns the pages: shared by the carousel (the pages side by side, one
// shown at a time) and by the dashboard's single grid on a wide screen. A touch that starts on a card
// while the layout is unlocked drags the card, so it is not a swipe; nor is one that starts while a
// display is being dragged. `go` is told the page to show, kept inside the pages that exist.
export function useSwipe({ count, current, go, editing = false, dragging = false }) {
  // Where the current touch started, or null when the touch does not count as a swipe.
  const start = useRef(null);

  function onTouchStart(event) {
    const touch = event.touches[0];
    const onCard = editing && event.target.closest && event.target.closest(".react-grid-item");
    start.current = dragging || onCard || !touch ? null : { x: touch.clientX, y: touch.clientY };
  }

  function onTouchEnd(event) {
    const origin = start.current;
    start.current = null;
    if (!origin) return;
    const touch = event.changedTouches[0];
    if (!touch) return;
    // A swipe to the left shows the next page (direction -1), to the right the previous one.
    const direction = swipeDirection(touch.clientX - origin.x, touch.clientY - origin.y, { dragging });
    if (direction === 0) return;
    const target = clampPage(current - direction, count);
    if (target !== current) go(target);
  }

  return { onTouchStart, onTouchEnd };
}

// The pages of the dashboard side by side, one shown at a time, as the home screens of a
// phone: a swipe with a finger turns the page, and so do the arrows (on a wide screen) and
// the dots at the bottom. The pages are laid out in a row and slid, so a swipe can show
// the next page as it moves.
//
// `pages` is one node per page. `editing` is true while the layout is unlocked; `dragging` is true
// while a display is being dragged.
//
// The page shown can be controlled: `page` is the index shown and `onPageChange` is told
// each change, so the owner (the dashboard) can use the same index for its own buttons. Without
// `page`, the carousel keeps its own index.
export default function PageCarousel({ pages, editing = false, dragging = false, page, onPageChange }) {
  const count = pages.length;
  const [internal, setInternal] = useState(0);
  const controlled = page !== undefined;
  // The page shown, kept inside the pages that exist (a page may have been removed since).
  const current = clampPage(controlled ? page : internal, count);

  function go(next) {
    const target = clampPage(next, count);
    if (!controlled) setInternal(target);
    if (onPageChange) onPageChange(target);
  }

  const swipe = useSwipe({ count, current, go, editing, dragging });

  return (
    <div className="carousel">
      <div className="carousel-viewport" onTouchStart={swipe.onTouchStart} onTouchEnd={swipe.onTouchEnd}>
        <div className="carousel-track" style={{ transform: `translateX(-${current * 100}%)` }}>
          {pages.map((node, position) => (
            // A page that is not shown is inert: its cards cannot be reached by keyboard or
            // pointer while they sit off screen.
            <div key={position} className="carousel-page" inert={position !== current}>
              {node}
            </div>
          ))}
        </div>
      </div>

      <PageControls current={current} count={count} onGo={go} />
    </div>
  );
}

// The arrows (on a wide screen) and the dots that turn the pages, for `count` pages with `current`
// shown. Nothing is drawn for a single page. Used by the carousel and by the dashboard's single grid.
export function PageControls({ current, count, onGo }) {
  if (count <= 1) return null;
  return (
    <>
      <button
        type="button"
        className="carousel-arrow previous"
        aria-label="Previous page"
        disabled={current === 0}
        onClick={() => onGo(current - 1)}
      >
        <UI.previous size={22} strokeWidth={2} aria-hidden="true" />
      </button>
      <button
        type="button"
        className="carousel-arrow next"
        aria-label="Next page"
        disabled={current === count - 1}
        onClick={() => onGo(current + 1)}
      >
        <UI.next size={22} strokeWidth={2} aria-hidden="true" />
      </button>
      <div className="carousel-dots">
        {Array.from({ length: count }, (_, position) => (
          <button
            key={position}
            type="button"
            className={position === current ? "carousel-dot active" : "carousel-dot"}
            aria-label={`Page ${position + 1} of ${count}`}
            aria-current={position === current ? "page" : undefined}
            onClick={() => onGo(position)}
          />
        ))}
      </div>
    </>
  );
}
