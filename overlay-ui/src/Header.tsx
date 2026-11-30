import { cap, clock, leader } from "./format";
import type { Route } from "./hooks/useHashRoute";
import { usePywebview } from "./hooks/usePywebview";
import type { GraphState, GraphView } from "./types";

interface Props {
  state: GraphState | null;
  /** what's drawn right now; for a replay, its status, clock and odds at the playback position */
  view: GraphView | null;
  connected: boolean;
  route: Route;
  /** hide the Games / Back to live buttons (e.g. in OBS) */
  showNav: boolean;
  onLive: () => void;
}

export function Header({ state, view, connected, route, showNav, onLive }: Props) {
  const win = usePywebview();
  const last = view?.points.at(-1);

  return (
    <header>
      <span className="title">Win probability</span>
      <StatusChip state={state} view={view} connected={connected} />
      {state?.my_team && <span className={`chip ${state.my_team}`}>You: {state.my_team.toUpperCase()}</span>}
      {state?.p_draft != null && <span className="chip">Draft: Blue {Math.round(state.p_draft * 100)}%</span>}
      <span className="spacer" />
      {showNav && state?.mode === "replay" && (
        <button className="nav" onClick={onLive}>Back to live</button>
      )}
      {showNav && route === "overlay" &&
        (win ? (
          <button className="nav" onClick={() => win.open_picker()} title="Opens the game list in your browser">Games</button>
        ) : (
          <a className="nav" href="#/games">Games</a>
        ))}
      {last && <Readout p={last[1]} />}
      {win && (
        <button className="close" onClick={() => win.close()} title="Close" aria-label="Close">
          ✕
        </button>
      )}
    </header>
  );
}

function StatusChip({ state, view, connected }: { state: GraphState | null; view: GraphView | null; connected: boolean }) {
  if (!connected) return <span className="chip">Disconnected: is lolpred.overlay running?</span>;
  if (!state || !view) return <span className="chip">Connecting…</span>;
  const at = clock(view.clock);
  switch (view.status) {
    case "waiting":
      return <span className="chip">Waiting for game</span>;
    case "live":
      return <span className="chip live">LIVE {at}</span>;
    case "replay":
      return <span className="chip">{state.label ?? "Replay"} {at}</span>;
    case "ended":
      return <span className="chip">{state.winner ? `${cap(state.winner)} won` : "Game over"} · {at}</span>;
  }
}

/** The side that's ahead and its chance to win, e.g. "BLUE 63%". */
function Readout({ p }: { p: number }) {
  const { side, pct } = leader(p);
  return (
    <span className={`readout ${side}`}>
      <small>{side.toUpperCase()}</small>
      {pct}%
    </span>
  );
}
