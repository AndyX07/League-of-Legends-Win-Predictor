import { useState } from "react";
import { clock as formatClock } from "./format";
import { SKIP_SECONDS, SPEEDS } from "./playback";
import type { Playback, PlaybackCommand } from "./types";

interface Props {
  playback: Playback;
  /** the position being shown right now, in game seconds */
  clock: number;
  onCommand: (cmd: PlaybackCommand) => void;
  /** while the scrubber is dragged, the position to preview (null when let go) */
  onScrub: (t: number | null) => void;
  /** overlay view: float over the bottom of the graph, shown on hover */
  floating?: boolean;
}

/** Replay controls: start, back 30 s, play/pause, forward 30 s, end, a scrubber and speeds. */
export function PlaybackBar({ playback, clock, onCommand, onScrub, floating = false }: Props) {
  const [drag, setDrag] = useState<number | null>(null);
  const atEnd = clock >= playback.duration;
  const shown = drag ?? clock;

  function scrub(t: number) {
    setDrag(t);
    onScrub(t);
  }
  function commit() {
    if (drag == null) return;
    onCommand({ seek: drag });
    setDrag(null);
  }

  return (
    <div className={`playback${floating ? " floating" : ""}${playback.playing ? "" : " paused"}`}>
      <button className="icon" onClick={() => onCommand({ seek: 0 })} title="Back to the start (Home)" aria-label="Back to the start">
        <Icon d="M5 4h2v16H5zM20 4v16L9 12z" />
      </button>
      <button className="skip" onClick={() => onCommand({ seek: Math.max(0, clock - SKIP_SECONDS) })} title={`Back ${SKIP_SECONDS} s (←)`}>
        −{SKIP_SECONDS}s
      </button>
      <button
        className="icon toggle"
        onClick={() => onCommand({ play: !playback.playing })}
        title={playback.playing ? "Pause (Space)" : atEnd ? "Play again (Space)" : "Play (Space)"}
        aria-label={playback.playing ? "Pause" : "Play"}
      >
        {playback.playing ? <Icon d="M6 4h4v16H6zM14 4h4v16h-4z" /> : <Icon d="M7 4v16l13-8z" />}
      </button>
      <button className="skip" onClick={() => onCommand({ seek: clock + SKIP_SECONDS })} title={`Forward ${SKIP_SECONDS} s (→)`}>
        +{SKIP_SECONDS}s
      </button>
      <button className="icon" onClick={() => onCommand({ seek: playback.duration })} title="Skip to the end (End)" aria-label="Skip to the end">
        <Icon d="M17 4h2v16h-2zM4 4v16l11-8z" />
      </button>

      <input
        className="scrubber"
        type="range"
        min={0}
        max={playback.duration}
        step={1}
        value={shown}
        aria-label="Replay position"
        onChange={e => scrub(Number(e.target.value))}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
        style={{ "--progress": `${(shown / playback.duration) * 100}%` } as React.CSSProperties}
      />
      <span className="time">
        {formatClock(shown)} / {formatClock(playback.duration)}
      </span>

      <div className="speeds" role="group" aria-label="Playback speed">
        {SPEEDS.map(s => (
          <button key={s} aria-pressed={playback.speed === s} onClick={() => onCommand({ speed: s })} title={`${s}× speed`}>
            {s}×
          </button>
        ))}
      </div>
    </div>
  );
}

function Icon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" width={14} height={14} aria-hidden="true">
      <path d={d} fill="currentColor" />
    </svg>
  );
}
