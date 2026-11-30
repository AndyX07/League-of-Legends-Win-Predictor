import { MARKERS, type MarkerGroup } from "./markers";

const TOWER_PATH = "M-5,7 L-5,-3 L-6,-3 L-6,-7 L-3,-7 L-3,-5 L-1,-5 L-1,-7 L1,-7 L1,-5 L3,-5 L3,-7 L6,-7 L6,-3 L5,-3 L5,7 Z";

/** One objective icon: filled with the objective's colour, ringed with the team's. */
export function Marker({ group, x, y }: { group: MarkerGroup; x: number; y: number }) {
  const spec = MARKERS[group.kind];
  const team = `var(--${group.team})`;
  const fill = spec.fill(group.detail);
  const ring = { stroke: team, strokeWidth: 2 };

  return (
    <g className="marker" transform={`translate(${x},${y})`}>
      {spec.shape === "tower" && <path d={TOWER_PATH} style={{ fill: team }} />}
      {spec.shape === "diamond" && <rect x={-6} y={-6} width={12} height={12} rx={2} transform="rotate(45)" fill={fill} style={ring} />}
      {spec.shape === "hex" && <polygon points="0,-8 7,-4 7,4 0,8 -7,4 -7,-4" fill={fill} style={ring} />}
      {spec.shape === "circle" && <circle r={7.5} fill={fill} style={{ ...ring, strokeWidth: 2.2 }} />}
      {/* dy=0.35em: capitals are about 0.7em tall, so this puts the letter's middle on the
          icon's centre. (dominant-baseline: central lands a little low with some fonts.) */}
      {spec.letter && <text dy="0.35em">{spec.letter}</text>}
      {group.count > 1 && <text className="count" x={10} y={-7} dy="0.35em">×{group.count}</text>}
    </g>
  );
}
