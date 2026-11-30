import { cap, clock } from "../format";
import type { GameEvent, MarkerKind } from "../types";

export type MarkerShape = "circle" | "diamond" | "hex" | "tower";

interface MarkerSpec {
  letter: string;
  shape: MarkerShape;
  fill: (detail: string) => string;
  name: (detail: string) => string;
}

const DRAGON_COLORS: Record<string, string> = {
  fire: "#ff7a3d", infernal: "#ff7a3d", earth: "#c99152", mountain: "#c99152",
  water: "#3fc5dc", ocean: "#3fc5dc", air: "#dfe7f1", cloud: "#dfe7f1",
  hextech: "#33e0cf", chemtech: "#9ddc4e", elder: "#d9c8ff",
};

export const MARKERS: Record<MarkerKind, MarkerSpec> = {
  dragon: { letter: "D", shape: "circle", fill: d => DRAGON_COLORS[d] ?? "#e6a35c", name: d => `${cap(d) || "Elemental"} dragon` },
  elder: { letter: "E", shape: "circle", fill: () => DRAGON_COLORS.elder, name: () => "Elder dragon" },
  baron: { letter: "B", shape: "diamond", fill: () => "#b07cff", name: () => "Baron Nashor" },
  herald: { letter: "H", shape: "circle", fill: () => "#8f7bff", name: () => "Rift Herald" },
  grub: { letter: "G", shape: "circle", fill: () => "#c3a6ff", name: () => "Void grubs" },
  tower: { letter: "", shape: "tower", fill: () => "", name: () => "Tower" },
  inhib: { letter: "I", shape: "hex", fill: () => "#f2f4f8", name: () => "Inhibitor" },
};

export interface MarkerGroup extends GameEvent {
  /** how many of this objective the team took in a row (e.g. 3 void grubs) */
  count: number;
}

/** Merge the same objective taken by the same team within `window` seconds into one marker. */
export function groupEvents(events: GameEvent[], window = 30): MarkerGroup[] {
  const groups: (MarkerGroup & { last: number })[] = [];
  for (const e of [...events].sort((a, b) => a.t - b.t)) {
    const g = groups.find(g => g.kind === e.kind && g.team === e.team && e.t - g.last <= window);
    if (g) {
      g.count += 1;
      g.last = e.t;
    } else {
      groups.push({ ...e, count: 1, last: e.t });
    }
  }
  return groups.map(({ last: _last, ...g }) => g);
}

/** Room a marker needs to its right: the icon, plus its "×3" label if it has one. */
export function markerWidth(g: MarkerGroup): number {
  return g.count > 1 ? 25 : 17;
}

/**
 * Place markers in two rows without overlaps. Each goes in row 0 if it fits, else row 1;
 * if both rows are crowded it goes in the emptier one, nudged right just past its neighbour.
 * xs must be sorted; widths[i] is the room marker i needs to its right.
 */
export function layoutMarkers(xs: number[], widths: number[] = xs.map(() => 17)): { row: number; x: number }[] {
  const freeFrom = [-Infinity, -Infinity]; // first x where each row has space again
  return xs.map((x, i) => {
    const row = x >= freeFrom[0] ? 0 : x >= freeFrom[1] || freeFrom[1] < freeFrom[0] ? 1 : 0;
    const placed = Math.max(x, freeFrom[row]);
    freeFrom[row] = placed + widths[i];
    return { row, x: placed };
  });
}

export function markerLabel(g: MarkerGroup): string {
  const spec = MARKERS[g.kind];
  return `${clock(g.t)}   ${cap(g.team)}: ${spec.name(g.detail)}${g.count > 1 ? ` ×${g.count}` : ""}`;
}
