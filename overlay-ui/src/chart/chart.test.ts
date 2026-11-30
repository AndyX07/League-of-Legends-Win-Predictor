import { describe, expect, it } from "vitest";
import { clock, leader } from "../format";
import type { GameEvent } from "../types";
import { groupEvents, layoutMarkers, markerLabel } from "./markers";
import { MARGIN, makeScale, nearestPoint, probabilityPaths, timeSpan } from "./scale";

const ev = (t: number, kind: GameEvent["kind"], team: GameEvent["team"], detail = ""): GameEvent => ({ t, kind, team, detail });

describe("groupEvents", () => {
  it("merges the same objective taken by the same team close together", () => {
    const groups = groupEvents([ev(370, "grub", "blue"), ev(361, "grub", "blue"), ev(380, "grub", "blue")]);
    expect(groups).toEqual([{ ...ev(361, "grub", "blue"), count: 3 }]);
  });

  it("keeps different teams, kinds and far-apart events separate", () => {
    const groups = groupEvents([ev(600, "tower", "blue"), ev(605, "tower", "red"), ev(700, "tower", "blue"), ev(610, "dragon", "blue", "fire")]);
    expect(groups.map(g => [g.t, g.kind, g.team, g.count])).toEqual([
      [600, "tower", "blue", 1],
      [605, "tower", "red", 1],
      [610, "dragon", "blue", 1],
      [700, "tower", "blue", 1],
    ]);
  });
});

describe("layoutMarkers", () => {
  it("uses the second row only when markers would overlap, and nudges when both are full", () => {
    expect(layoutMarkers([100, 110, 150, 155, 160])).toEqual([
      { row: 0, x: 100 },
      { row: 1, x: 110 },
      { row: 0, x: 150 },
      { row: 1, x: 155 },
      { row: 0, x: 167 },
    ]);
  });

  it("leaves extra room after a marker with a count label", () => {
    expect(layoutMarkers([100, 120, 130], [25, 17, 17]).map(m => m.x)).toEqual([100, 120, 130]);
    expect(layoutMarkers([100, 120, 130], [25, 17, 17]).map(m => m.row)).toEqual([0, 1, 0]);
  });
});

describe("markerLabel", () => {
  it("names the objective, team, time and count", () => {
    expect(markerLabel({ ...ev(1354, "baron", "red"), count: 1 })).toBe("22:34   Red: Baron Nashor");
    expect(markerLabel({ ...ev(361, "grub", "blue"), count: 3 })).toBe("6:01   Blue: Void grubs ×3");
    expect(markerLabel({ ...ev(450, "dragon", "blue", "hextech"), count: 1 })).toBe("7:30   Blue: Hextech dragon");
  });
});

describe("scale", () => {
  it("live games show at least 15 minutes plus headroom; finished games fit exactly", () => {
    expect(timeSpan("live", 300)).toBe(900);
    expect(timeSpan("live", 1000)).toBe(1140);
    expect(timeSpan("ended", 1714.5)).toBe(1740);
  });

  it("maps 100% to the top, 50% to the middle and back from pixels to time", () => {
    const s = makeScale(500, 200, 600);
    expect(s.y(1)).toBe(MARGIN.top);
    expect(s.y(0)).toBe(200 - MARGIN.bottom);
    expect(s.mid).toBe((s.top + s.bottom) / 2);
    expect(s.t(s.x(321))).toBeCloseTo(321);
  });

  it("finds the nearest point in time", () => {
    const pts: [number, number][] = [[0, 0.5], [60, 0.6], [70, 0.4]];
    expect(nearestPoint(pts, 64)?.[0]).toBe(60);
    expect(nearestPoint(pts, 66)?.[0]).toBe(70);
    expect(nearestPoint(pts, 999)?.[0]).toBe(70);
    expect(nearestPoint([], 5)).toBeUndefined();
  });

  it("closes the area along the 50% line", () => {
    const s = makeScale(500, 200, 600);
    const { line, area } = probabilityPaths([[0, 0.5], [300, 1]], s);
    expect(line.startsWith("M")).toBe(true);
    expect(area.endsWith(`${s.mid.toFixed(1)}Z`)).toBe(true);
  });
});

describe("format", () => {
  it("formats clocks and leaders", () => {
    expect(clock(754.9)).toBe("12:34");
    expect(leader(0.37)).toEqual({ side: "red", pct: 63 });
    expect(leader(0.5)).toEqual({ side: "blue", pct: 50 });
  });
});
