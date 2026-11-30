import { describe, expect, it } from "vitest";
import { timeSpan } from "./chart/scale";
import { graphView, playbackPosition, pointsUpTo } from "./playback";
import type { GraphState, Playback, Point } from "./types";

const pb = (over: Partial<Playback> = {}): Playback => ({
  playing: true, speed: 30, position: 100, anchor_ms: 1_000_000, duration: 1800, ...over,
});

describe("playbackPosition", () => {
  it("moves `speed` game seconds per real second while playing", () => {
    expect(playbackPosition(pb(), 1_000_000)).toBe(100);
    expect(playbackPosition(pb(), 1_002_000)).toBe(160); // 2 s at 30×
    expect(playbackPosition(pb({ speed: 120 }), 1_000_500)).toBe(160);
  });

  it("stays put while paused, and never leaves the game", () => {
    expect(playbackPosition(pb({ playing: false }), 9_999_999)).toBe(100);
    expect(playbackPosition(pb(), 1_000_000 + 3_600_000)).toBe(1800);
    expect(playbackPosition(pb({ position: 0 }), 999_000)).toBe(0);
  });
});

describe("pointsUpTo", () => {
  const pts: Point[] = [[0, 0.5], [60, 0.6], [70, 0.4], [80, 0.8]];

  it("adds an in-between point so the line grows smoothly", () => {
    expect(pointsUpTo(pts, 65)).toEqual([[0, 0.5], [60, 0.6], [65, 0.5]]);
    expect(pointsUpTo(pts, 30)).toEqual([[0, 0.5], [30, 0.55]]);
  });

  it("ends exactly on a real point when the clock is on one", () => {
    expect(pointsUpTo(pts, 70)).toEqual([[0, 0.5], [60, 0.6], [70, 0.4]]);
    expect(pointsUpTo(pts, 500)).toEqual(pts);
  });
});

describe("graphView", () => {
  const state: GraphState = {
    mode: "replay", status: "replay", clock: 0,
    points: [[0, 0.5], [60, 0.7], [120, 1]],
    events: [{ t: 30, kind: "grub", team: "blue", detail: "" }, { t: 90, kind: "tower", team: "red", detail: "" }],
    playback: pb({ position: 45, playing: false, duration: 120 }),
  };

  it("shows a replay only up to the playback position", () => {
    const v = graphView(state, 0, null);
    expect(v.clock).toBe(45);
    expect(v.status).toBe("replay");
    const [t, p] = v.points.at(-1)!;
    expect(t).toBe(45);
    expect(p).toBeCloseTo(0.65);
    expect(v.events.map(e => e.kind)).toEqual(["grub"]);
    expect(v.duration).toBe(120);
  });

  it("follows the scrubber while it's dragged, and ends at the end", () => {
    expect(graphView(state, 0, 100).events).toHaveLength(2);
    expect(graphView(state, 0, 120).status).toBe("ended");
  });

  it("passes live games through as they are", () => {
    const live: GraphState = { ...state, mode: "live", status: "live", clock: 75, playback: null };
    expect(graphView(live, 0, null)).toMatchObject({ status: "live", clock: 75, points: live.points, duration: null });
  });
});

describe("timeSpan for replays", () => {
  it("always spans the whole game, so the axis doesn't move while it plays", () => {
    expect(timeSpan("replay", 100, 1715.5)).toBe(1740);
    expect(timeSpan("replay", 1700, 1715.5)).toBe(1740);
  });
});
