import { useState } from "react";
import { KIND_LABELS, KINDS, titleOf } from "../../lib/displays.js";
import { addDisplay, pageCountOf } from "../../lib/settings.js";
import { UI } from "../../lib/icons.js";
import { blankFields, displayFrom, optionProblem } from "../../lib/displayFields.js";
import OptionFields from "../common/OptionFields.jsx";

// The kinds the form offers: every kind except the plain metric, which stays readable
// in saved dashboards but is not added any more.
const ADDABLE_KINDS = KINDS.filter((item) => item !== "metric");

// The form that adds a display, and the list of the displays with a button to remove
// each one. The changes are returned to the caller, which saves them.
// `embedded` shows the form at once, without the toggle button, for a panel of the dashboard:
// after a successful add, `onDone` is called so that the panel can close. `initialPage` is the
// page the form starts on (0 is the first page).
export default function Editor({ web, onChange, embedded = false, initialPage = 0, onDone }) {
  // The plain metric blocks are no longer offered: the hardware blocks (processor,
  // graphics card, memory, drive) already show the same figures with their details.
  const [kind, setKind] = useState("processor");
  // The options of the kind, changed by the shared OptionFields controls.
  const [fields, setFields] = useState(() => ({
    ...blankFields(),
    feed: web.feeds[0]?.name || "",
    place: web.places[0]?.name || "",
  }));
  // The page the new display goes on (0 is the first page).
  const [page, setPage] = useState(initialPage);
  const [message, setMessage] = useState("");
  // On a phone the add form is folded until its button is pressed; on wider screens it is always shown.
  const [adding, setAdding] = useState(false);
  const open = embedded || adding;

  function change(patch) {
    setFields((current) => ({ ...current, ...patch }));
  }

  function add(event) {
    event.preventDefault();
    const problem = optionProblem(kind, fields);
    if (problem) return setMessage(problem);
    const display = displayFrom(kind, fields);
    onChange(addDisplay(web, display, page));
    if (embedded) {
      if (onDone) onDone();
      return;
    }
    setMessage(`Added: ${titleOf(display)}.`);
  }

  return (
    <section className={embedded ? "editor editor-embedded" : "editor"}>
      {embedded ? null : (
        <button type="button" className="primary add-toggle" aria-expanded={adding} onClick={() => setAdding((value) => !value)}>
          <UI.add size={16} aria-hidden="true" />
          {adding ? "Close" : "Add widget"}
        </button>
      )}

      {open ? (
      <form className="add-form editor-form" onSubmit={add}>
        <h3>Add a display</h3>
        <label>
          Kind
          <select value={kind} onChange={(event) => setKind(event.target.value)}>
            {ADDABLE_KINDS.map((item) => (
              <option key={item} value={item}>{KIND_LABELS[item]}</option>
            ))}
          </select>
        </label>

        <label>
          Page
          <select value={page} onChange={(event) => setPage(Number(event.target.value))}>
            {Array.from({ length: pageCountOf(web) }, (_, index) => (
              <option key={index} value={index}>Page {index + 1}</option>
            ))}
          </select>
        </label>

        <OptionFields kind={kind} web={web} fields={fields} onChange={change} />

        <button type="submit" className="primary">
          <UI.add size={16} aria-hidden="true" />
          Add display
        </button>
        {message ? <p className="notice" role="status">{message}</p> : null}
      </form>
      ) : null}
    </section>
  );
}
