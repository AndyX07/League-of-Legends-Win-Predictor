import type { GraphState, GraphView, Playback, Point } from "./types";

/** Replay speeds offered in the playback bar (game seconds per real second). */
export const SPEEDS = [1, 5, 10, 30, 60, 120];
export const DEFAULT_SPEED = 30;
/** How far the skip buttons and arrow keys jump, in game seconds. */
export const SKIP_SECONDS = 30;

/**
 * Where a replay is at `nowMs`. The server sends where playback was at `anchor_ms`; while it's
 * playing, every real second adds `speed` game seconds. Every page works this out by itself each
 * frame, which is what makes the animation smooth and keeps all the views in step.
 */
export function playbackPosition(pb: Playback, nowMs: number): number {
  const pos = pb.playing ? pb.position + ((nowMs - pb.anchor_ms) / 1000) * pb.speed : pb.position;
  return Math.min(Math.max(pos, 0), pb.duration);
}

/**
 * The points up to `clock`, ending exactly at `clock`. Points are 10 game seconds apart, so the
 * last one is interpolated between its neighbours: the line grows continuously instead of jumping.
 */
export function pointsUpTo(points: Point[], clock: number): Point[] {
  let i = 0;
  while (i < points.length && points[i][0] <= clock) i++;
  const shown = points.slice(0, i);
  const prev = shown[shown.length - 1];
  const next = points[i];
  if (prev && next && clock > prev[0]) {
    const f = (clock - prev[0]) / (next[0] - prev[0]);
    shown.push([clock, prev[1] + f * (next[1] - prev[1])]);
  }
  return shown;
}

/** What to draw at `nowMs`; `scrub` overrides the position while the scrubber is being dragged. */
export function graphView(state: GraphState, nowMs: number, scrub: number | null): GraphView {
  const pb = state.playback;
  if (!pb) {
    return { status: state.status, clock: state.clock, points: state.points, events: state.events, duration: null };
  }
  const clock = scrub ?? playbackPosition(pb, nowMs);
  return {
    status: clock >= pb.duration ? "ended" : "replay",
    clock,
    points: pointsUpTo(state.points, clock),
    events: state.events.filter(e => e.t <= clock),
    duration: pb.duration,
  };
}

const SPEED_KEY = "lolpred.replaySpeed";

/** The last speed picked in this browser, used when starting the next replay. */
export function savedSpeed(): number {
  try {
    const s = Number(localStorage.getItem(SPEED_KEY));
    return SPEEDS.includes(s) ? s : DEFAULT_SPEED;
  } catch {
    return DEFAULT_SPEED; // storage blocked (private window): fall back quietly
  }
}

export function saveSpeed(speed: number): void {
  try {
    localStorage.setItem(SPEED_KEY, String(speed));
  } catch {
    // not remembering it is fine
  }
}
