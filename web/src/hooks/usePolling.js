import { useEffect, useRef, useState } from "react";

// Calls `load` now, then every `seconds`, for as long as the component is shown. The
// page stops asking while it is in the background, and asks again when it comes back.
// Returns { data, error, loading } where `error` is the last failure (cleared by the
// next success), and `data` keeps the last good answer when a later call fails.
export function usePolling(load, seconds, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const loadRef = useRef(load);
  loadRef.current = load;

  useEffect(() => {
    let cancelled = false;
    let timer = null;

    async function tick() {
      if (document.visibilityState === "visible") {
        try {
          const data = await loadRef.current();
          if (!cancelled) setState({ data, error: null, loading: false });
        } catch (error) {
          if (!cancelled) setState((previous) => ({ data: previous.data, error, loading: false }));
        }
      }
      if (!cancelled) timer = window.setTimeout(tick, seconds * 1000);
    }

    function wake() {
      if (document.visibilityState === "visible") {
        window.clearTimeout(timer);
        tick();
      }
    }

    tick();
    document.addEventListener("visibilitychange", wake);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", wake);
    };
    // The caller lists what the call depends on (a place, a mode...).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seconds, ...deps]);

  return state;
}
