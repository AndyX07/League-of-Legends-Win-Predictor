import type { Side } from "./types";

/** 754.2 -> "12:34" */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function cap(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1) : "";
}

/** 1778109145726 -> "Nov 3, 6:12 PM" in the viewer's locale */
export function playedAt(ms: number): string {
  const d = new Date(ms);
  return `${d.toLocaleDateString(undefined, { month: "short", day: "numeric" })}, ${d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`;
}

/** 12359 -> "12.4k" */
export function kilo(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

/** Who is ahead and by how much: 0.37 -> { side: "red", pct: 63 } */
export function leader(p: number): { side: Side; pct: number } {
  return p >= 0.5 ? { side: "blue", pct: Math.round(p * 100) } : { side: "red", pct: Math.round((1 - p) * 100) };
}
