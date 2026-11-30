import { useId, useMemo, useState, type CSSProperties } from "react";
import { cap, clock, leader } from "../format";
import { useElementSize } from "../hooks/useElementSize";
import type { GraphView, Status } from "../types";
import { Marker } from "./Marker";
import { groupEvents, layoutMarkers, markerLabel, markerWidth } from "./markers";
import { MARGIN, makeScale, nearestPoint, probabilityPaths, timeSpan, type Scale } from "./scale";

/** y of the two rows of objective markers, inside the top margin */
const MARKER_ROWS = [10, 28];

interface Props {
  view: GraphView | null;
  /** replays: clicking the graph jumps to that moment */
  onSeek?: (t: number) => void;
}

export function WinProbabilityChart({ view, onSeek }: Props) {
  const [ref, size] = useElementSize<HTMLDivElement>();
  const [hover, setHover] = useState<{ x: number; y: number } | null>(null);
  const clipId = useId().replace(/[^\w-]/g, ""); // unique ids for the SVG clip paths

  const points = view?.points ?? [];
  const events = view?.events;
  const lastT = points.length ? points[points.length - 1][0] : 0;
  const tMax = timeSpan(view?.status, lastT, view?.duration);
  const scale = useMemo(
    () => (size && size.width > 0 && size.height > 0 ? makeScale(size.width, size.height, tMax) : null),
    [size, tMax],
  );
  const paths = useMemo(() => (scale ? probabilityPaths(points, scale) : null), [points, scale]);
  const markers = useMemo(() => {
    if (!scale) return [];
    const groups = groupEvents(events ?? []);
    const placed = layoutMarkers(groups.map(g => scale.x(g.t)), groups.map(markerWidth));
    return groups.map((group, i) => ({ group, x: placed[i].x, y: MARKER_ROWS[placed[i].row], label: markerLabel(group) }));
  }, [events, scale]);

  // Where a click would jump to, for replays: any moment of the game, played or not.
  const seekTime = (x: number) => (scale && view?.duration != null ? Math.min(Math.max(scale.t(x), 0), view.duration) : null);

  // Hovering a marker names the objective; hovering the graph shows the value at that moment,
  // or, past the playback position of a replay, where a click would jump to.
  let tip: { x: number; text: string } | null = null;
  let hoverLineX: number | null = null;
  if (hover && scale) {
    if (hover.y < MARGIN.top) {
      const hit = markers.find(m => Math.abs(m.x - hover.x) <= 9 && Math.abs(m.y - hover.y) <= 9);
      if (hit) tip = { x: hit.x, text: hit.label };
    } else {
      const t = scale.t(hover.x);
      const pt = t >= 0 && t <= lastT ? nearestPoint(points, t) : undefined;
      const jump = onSeek ? seekTime(hover.x) : null;
      if (pt) {
        hoverLineX = scale.x(pt[0]);
        const { side, pct } = leader(pt[1]);
        tip = { x: hoverLineX, text: `${clock(pt[0])}   ${cap(side)} ${pct}%` };
      } else if (jump != null && t > lastT) {
        hoverLineX = scale.x(jump);
        tip = { x: hoverLineX, text: `Jump to ${clock(jump)}` };
      }
    }
  }

  const live = view?.status === "live" || view?.status === "replay";
  const last = points[points.length - 1];

  return (
    <div
      className={`chart${onSeek ? " seekable" : ""}`}
      ref={ref}
      onMouseMove={e => {
        const r = e.currentTarget.getBoundingClientRect();
        setHover({ x: e.clientX - r.left, y: e.clientY - r.top });
      }}
      onMouseLeave={() => setHover(null)}
      onClick={e => {
        const r = e.currentTarget.getBoundingClientRect();
        const t = seekTime(e.clientX - r.left);
        if (onSeek && t != null && e.clientY - r.top >= MARGIN.top) onSeek(t);
      }}
    >
      {scale && (
        <svg width={scale.width} height={scale.height} role="img" aria-label="Win probability graph">
          <defs>
            <clipPath id={`${clipId}-blue`}>
              <rect x={0} y={0} width={scale.width} height={scale.mid} />
            </clipPath>
            <clipPath id={`${clipId}-red`}>
              <rect x={0} y={scale.mid} width={scale.width} height={scale.height - scale.mid} />
            </clipPath>
          </defs>

          <Grid scale={scale} />

          {paths && last ? (
            <>
              {/* One area shape, clipped twice: blue above the 50% line, red below it. */}
              <path className="area blue" d={paths.area} clipPath={`url(#${clipId}-blue)`} />
              <path className="area red" d={paths.area} clipPath={`url(#${clipId}-red)`} />
              <path className="line" d={paths.line} />
              {live && <circle cx={scale.x(last[0])} cy={scale.y(last[1])} r={3.5} fill="#fff" />}
            </>
          ) : (
            <EmptyMessage status={view?.status} scale={scale} />
          )}
          <line className="midline" x1={MARGIN.left} x2={scale.width - MARGIN.right} y1={scale.mid} y2={scale.mid} />

          {markers.map(m => (
            <Marker key={`${m.group.kind}-${m.group.team}-${m.group.t}`} group={m.group} x={m.x} y={m.y} />
          ))}
          {hoverLineX != null && (
            <line className="hover-line" x1={hoverLineX} x2={hoverLineX} y1={scale.top} y2={scale.bottom} />
          )}
        </svg>
      )}
      {tip && scale && (
        <div className="tip" style={tipPosition(tip.x, scale.width)}>
          {tip.text}
        </div>
      )}
    </div>
  );
}

/** A faint line per minute, labelled every 5 minutes (10 in long games), plus the % axis. */
function Grid({ scale }: { scale: Scale }) {
  const minutes = scale.tMax / 60;
  const every = minutes > 45 ? 10 : 5;
  const left = MARGIN.left;
  const right = scale.width - MARGIN.right;
  return (
    <g>
      {Array.from({ length: minutes + 1 }, (_, m) => (
        <line key={m} className={m % every ? "grid" : "grid major"} x1={scale.x(m * 60)} x2={scale.x(m * 60)} y1={scale.top} y2={scale.bottom} />
      ))}
      {Array.from({ length: Math.floor(minutes / every) + 1 }, (_, i) => (
        <text key={i} className="axis-label" x={scale.x(i * every * 60)} y={scale.height - 4} textAnchor="middle">
          {i * every}
        </text>
      ))}
      <line className="edge" x1={left} x2={right} y1={scale.top} y2={scale.top} />
      <line className="edge" x1={left} x2={right} y1={scale.bottom} y2={scale.bottom} />
      <text className="axis-label blue" x={left - 6} y={scale.top + 4} textAnchor="end">100%</text>
      <text className="axis-label" x={left - 6} y={scale.mid + 4} textAnchor="end">50%</text>
      <text className="axis-label red" x={left - 6} y={scale.bottom + 1} textAnchor="end">100%</text>
      <text className="side-tag blue" x={left + 6} y={scale.top + 12}>BLUE</text>
      <text className="side-tag red" x={left + 6} y={scale.bottom - 5}>RED</text>
    </g>
  );
}

function EmptyMessage({ status, scale }: { status: Status | undefined; scale: Scale }) {
  const cx = (MARGIN.left + scale.width - MARGIN.right) / 2;
  return (
    <g className="message">
      <text x={cx} y={scale.mid - 8}>{status === "waiting" ? "Waiting for a game…" : "No data yet"}</text>
      {status === "waiting" && (
        <text x={cx} y={scale.mid + 12} fontSize={11}>The graph starts when you load into a game.</text>
      )}
    </g>
  );
}

/** Tooltip to the right of the cursor, or to the left near the right edge. */
function tipPosition(x: number, width: number): CSSProperties {
  return x > width - 190 ? { right: width - x + 10, top: MARGIN.top + 4 } : { left: x + 10, top: MARGIN.top + 4 };
}
