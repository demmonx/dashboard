import { useState } from "react";
import { api, deviceLabel } from "../../lib/api.js";
import { UI } from "../../lib/icons.js";
import { Notice } from "../common/Card.jsx";

// The screen a new device sees before it is paired. Two steps: the device asks for a code
// (the computer shows it in a notice, for two minutes), then the user types the code here.
// Once it is accepted, the server gives the device a session in a cookie, and the
// dashboard loads.
export default function Pairing({ onPaired }) {
  const [asked, setAsked] = useState(false);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ text: "", error: false });
  const label = deviceLabel(navigator.userAgent);

  async function ask() {
    setBusy(true);
    setMessage({ text: "", error: false });
    try {
      await api.requestPairing(label);
      setAsked(true);
      setMessage({ text: "The code appears on the computer's screen for two minutes.", error: false });
    } catch (failure) {
      setMessage({ text: failure.message, error: true });
    } finally {
      setBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setMessage({ text: "", error: false });
    try {
      await api.pair(code.replace(/\D/g, ""), label);
      onPaired();
    } catch (failure) {
      setMessage({ text: failure.message, error: true });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="pairing card" aria-labelledby="pairing-title">
      <span className="pairing-mark" aria-hidden="true"><UI.token size={26} strokeWidth={1.9} /></span>
      <h2 id="pairing-title">Pair this device</h2>
      <p className="muted">
        Ask for a code, then type the six digits shown on the computer. You only do this once for
        this device.
      </p>
      <button type="button" className="primary" onClick={ask} disabled={busy}>
        <UI.refresh size={16} aria-hidden="true" />
        {asked ? "Ask again" : "Ask for a code"}
      </button>
      <form className="pairing-form" onSubmit={submit}>
        <label>
          Pairing code
          <input
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={7}
            placeholder="123 456"
            value={code}
            onChange={(event) => setCode(event.target.value)}
            required
          />
        </label>
        <button type="submit" disabled={busy || code.replace(/\D/g, "").length !== 6}>
          <UI.ok size={16} aria-hidden="true" />
          {busy ? "Pairing…" : "Pair"}
        </button>
      </form>
      {message.text ? <Notice icon={message.error ? UI.problem : UI.online}>{message.text}</Notice> : null}
    </section>
  );
}
