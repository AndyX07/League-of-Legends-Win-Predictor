import { cap, clock, kilo, playedAt } from "../format";
import type { GameSummary } from "../types";
import { ChampionIcon } from "./ChampionIcon";

/** Comebacks smaller than this aren't worth a tag. */
const COMEBACK_TAG_GOLD = 4000;

interface Props {
  game: GameSummary;
  showing: boolean;
  loading: boolean;
  disabled: boolean;
  onPlay: () => void;
}

export function GameRow({ game, showing, loading, disabled, onPlay }: Props) {
  const you = game.you;
  return (
    <li className={`game${showing ? " showing" : ""}`}>
      <div className="game-info">
        <div className="game-meta">
          <span className={`result ${game.winner}`}>{cap(game.winner)} won</span>
          <span>{playedAt(game.played_at)}</span>
          <span>{clock(game.duration_s)}</span>
          <span>Patch {game.patch}</span>
          {game.comeback_gold != null && game.comeback_gold >= COMEBACK_TAG_GOLD && (
            <span className="tag" title={`The winners were ${game.comeback_gold.toLocaleString()} gold behind at one point`}>
              {kilo(game.comeback_gold)} gold comeback
            </span>
          )}
          {game.in_training && (
            <span className="tag muted" title="The models were trained on this game, so its graph looks more certain than it should">
              trained on
            </span>
          )}
        </div>
        <div className="teams">
          <span className="team blue">
            {game.blue.map((c, i) => <ChampionIcon key={i} champion={c} highlight={you?.side === "blue" && you.champion.id === c.id} />)}
          </span>
          <span className="vs">vs</span>
          <span className="team red">
            {game.red.map((c, i) => <ChampionIcon key={i} champion={c} highlight={you?.side === "red" && you.champion.id === c.id} />)}
          </span>
          {you && (
            <span className={`you-result ${you.win ? "win" : "loss"}`}>
              {you.champion.name} · {you.win ? "Win" : "Loss"}
            </span>
          )}
        </div>
      </div>
      <button className="play" onClick={onPlay} disabled={disabled}>
        {loading ? "Loading…" : showing ? "Replay again" : "Replay"}
      </button>
    </li>
  );
}
