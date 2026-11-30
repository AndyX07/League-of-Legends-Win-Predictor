import { useEffect, useState } from "react";

interface WindowApi {
  close: () => void;
  open_picker: () => void;
}

declare global {
  interface Window {
    /** injected by pywebview when the page runs in `python -m lolpred.overlay --window` */
    pywebview?: { api: WindowApi };
  }
}

/** In --window mode, the Python functions the window exposes (it has no title bar); otherwise null. */
export function usePywebview(): WindowApi | null {
  const [ready, setReady] = useState(() => Boolean(window.pywebview?.api));

  useEffect(() => {
    const onReady = () => setReady(true);
    window.addEventListener("pywebviewready", onReady);
    return () => window.removeEventListener("pywebviewready", onReady);
  }, []);

  return ready && window.pywebview ? window.pywebview.api : null;
}
