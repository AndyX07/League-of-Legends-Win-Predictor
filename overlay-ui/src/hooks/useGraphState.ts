import { useCallback, useEffect, useRef, useState } from "react";
import type { GraphState } from "../types";

/**
 * Polls the Python overlay server for the current graph. State only changes when the
 * response changes, so nothing re-renders while a finished game sits on screen.
 * `refresh` polls right away, e.g. after switching to a replay; `apply` shows a state the
 * server just returned (from a playback command) without waiting for the next poll.
 */
export function useGraphState(intervalMs = 1000): {
  state: GraphState | null;
  connected: boolean;
  refresh: () => void;
  apply: (state: GraphState) => void;
} {
  const [state, setState] = useState<GraphState | null>(null);
  const [connected, setConnected] = useState(true);
  const lastBody = useRef("");
  const mounted = useRef(true);

  const refresh = useCallback(async () => {
    try {
      const res = await fetch("/api/state", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const body = await res.text();
      if (!mounted.current) return;
      setConnected(true);
      if (body !== lastBody.current) {
        lastBody.current = body;
        setState(JSON.parse(body) as GraphState);
      }
    } catch {
      if (!mounted.current) return;
      setConnected(false);
      lastBody.current = "";
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    refresh();
    const id = setInterval(refresh, intervalMs);
    return () => {
      mounted.current = false;
      clearInterval(id);
    };
  }, [refresh, intervalMs]);

  const apply = useCallback((next: GraphState) => {
    lastBody.current = ""; // the next poll replaces it either way
    setState(next);
  }, []);

  return { state, connected, refresh, apply };
}
