import type { Point, Status } from "../types";

/** Space around the plot: the marker rows live in the top margin, minute labels in the bottom one. */
export const MARGIN = { left: 40, right: 12, top: 40, bottom: 18 };

/**
 * Length of the time axis in seconds, rounded up to a whole minute. A replay always spans the
 * whole game (`duration`), so the axis stays put while it plays and the scrubber lines up with it.
 * A live game shows at least 15 minutes plus some room ahead of the newest point.
 */
export function timeSpan(status: Status | undefined, lastT: number, duration: number | null = null): number {
  const span = duration ?? (status === "ended" ? lastT : Math.max(15 * 60, lastT + 90));
  return Math.ceil(Math.max(span, 60) / 60) * 60;
}

export interface Scale {
  width: number;
  height: number;
  tMax: number;
  x: (t: number) => number;
  y: (p: number) => number;
  /** inverse of x: pixel -> game time */
  t: (x: number) => number;
  top: number;
  mid: number;
  bottom: number;
}

/** Maps game time to x (left to right) and blue's win probability to y (100% at the top). */
export function makeScale(width: number, height: number, tMax: number): Scale {
  const plotW = width - MARGIN.left - MARGIN.right;
  const plotH = height - MARGIN.top - MARGIN.bottom;
  const x = (t: number) => MARGIN.left + (t / tMax) * plotW;
  const y = (p: number) => MARGIN.top + (1 - p) * plotH;
  return { width, height, tMax, x, y, t: px => ((px - MARGIN.left) / plotW) * tMax, top: y(1), mid: y(0.5), bottom: y(0) };
}

/** The point closest in time to t (points are sorted by time). */
export function nearestPoint(points: Point[], t: number): Point | undefined {
  let lo = 0;
  let hi = points.length - 1;
  if (hi < 0) return undefined;
  while (lo < hi) {
    const m = (lo + hi) >> 1;
    if (points[m][0] < t) lo = m + 1;
    else hi = m;
  }
  const prev = points[lo - 1];
  return prev && t - prev[0] < points[lo][0] - t ? prev : points[lo];
}

/** SVG path for the probability line, and the closed area between it and the 50% line. */
export function probabilityPaths(points: Point[], scale: Scale): { line: string; area: string } {
  if (!points.length) return { line: "", area: "" };
  const coords = points.map(([t, p]) => `${scale.x(t).toFixed(1)},${scale.y(p).toFixed(1)}`);
  const line = `M${coords.join("L")}`;
  const first = scale.x(points[0][0]).toFixed(1);
  const last = scale.x(points[points.length - 1][0]).toFixed(1);
  const mid = scale.mid.toFixed(1);
  return { line, area: `M${first},${mid}L${coords.join("L")}L${last},${mid}Z` };
}
