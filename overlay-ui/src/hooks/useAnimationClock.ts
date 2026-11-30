import { useEffect, useState } from "react";

/**
 * The current time, updated every animation frame (about 60 times a second) while `active`,
 * so a replay redraws smoothly. When not active it stops, and nothing re-renders.
 */
export function useAnimationClock(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    setNow(Date.now());
    if (!active) return;
    let id = requestAnimationFrame(function tick() {
      setNow(Date.now());
      id = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(id);
  }, [active]);

  return now;
}
