import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../api";
import { savedSpeed } from "../playback";
import type { GameSummary, GamesQuery, GraphState } from "../types";
import { GameRow } from "./GameRow";

const PAGE_SIZE = 30;
const LAST_RIOT_ID = "lolpred.lastRiotId";

type Tab = "dataset" | "player";

interface Props {
  state: GraphState | null;
  /** show the state the server returned for the new replay right away */
  onShow: (state: GraphState) => void;
}

/** Pick a finished game to show on the graph: from your dataset, or any player's recent games. */
export function GamePicker({ state, onShow }: Props) {
  const [tab, setTab] = useState<Tab>("dataset");
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Starts playing from 0:00 at the last speed picked in the playback bar; the bar can then
  // pause, skip, scrub or change speed while it plays.
  async function play(matchId: string, puuid?: string) {
    setLoadingId(matchId);
    setError(null);
    try {
      onShow(await api.replay({ match_id: matchId, speed: savedSpeed(), puuid }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLoadingId(null);
    }
  }

  const rowProps = (game: GameSummary, puuid?: string) => ({
    game,
    showing: state?.mode === "replay" && state.match_id === game.match_id,
    loading: loadingId === game.match_id,
    disabled: loadingId !== null,
    onPlay: () => play(game.match_id, puuid),
  });

  return (
    <section className="picker">
      <div className="picker-toolbar">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "dataset"} onClick={() => setTab("dataset")}>Your dataset</button>
          <button role="tab" aria-selected={tab === "player"} onClick={() => setTab("player")}>Look up a player</button>
        </div>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {tab === "dataset" ? <DatasetGames rowProps={rowProps} /> : <PlayerGames rowProps={rowProps} />}
    </section>
  );
}

type RowProps = (game: GameSummary, puuid?: string) => Parameters<typeof GameRow>[0];

function DatasetGames({ rowProps }: { rowProps: RowProps }) {
  const [split, setSplit] = useState<NonNullable<GamesQuery["split"]>>("test");
  const [sort, setSort] = useState<NonNullable<GamesQuery["sort"]>>("comeback");
  const [champion, setChampion] = useState("");
  const [games, setGames] = useState<GameSummary[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Reload from the first page whenever a filter changes (champion search waits for typing to pause).
  useEffect(() => {
    let stale = false;
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await api.games({ split, sort, champion: champion.trim() || null, limit: PAGE_SIZE, offset: 0 });
        if (stale) return;
        setGames(res.games);
        setTotal(res.total);
        setError(null);
      } catch (e) {
        if (!stale) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!stale) setLoading(false);
      }
    }, champion ? 300 : 0);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [split, sort, champion]);

  async function loadMore() {
    setLoading(true);
    try {
      const res = await api.games({ split, sort, champion: champion.trim() || null, limit: PAGE_SIZE, offset: games.length });
      setGames(g => [...g, ...res.games]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <div className="filters">
        <label>
          Sort
          <select value={sort} onChange={e => setSort(e.target.value as typeof sort)}>
            <option value="comeback">Biggest comebacks</option>
            <option value="newest">Newest</option>
            <option value="longest">Longest</option>
          </select>
        </label>
        <label>
          Champion
          <input type="search" placeholder="e.g. Jinx" value={champion} maxLength={30} onChange={e => setChampion(e.target.value)} />
        </label>
        <label className="check" title="Test-set games were never seen by the models, so their graphs are an honest picture">
          <input type="checkbox" checked={split === "test"} onChange={e => setSplit(e.target.checked ? "test" : "all")} />
          Unseen games only
        </label>
        {total != null && <span className="count">{total.toLocaleString()} games</span>}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <ul className="games">
        {games.map(g => <GameRow key={g.match_id} {...rowProps(g)} />)}
      </ul>
      {!loading && total === 0 && <p className="empty">No games match.</p>}
      {total != null && games.length < total && (
        <button className="more" onClick={loadMore} disabled={loading}>{loading ? "Loading…" : "Load more"}</button>
      )}
    </>
  );
}

function PlayerGames({ rowProps }: { rowProps: RowProps }) {
  const [riotId, setRiotId] = useState(() => {
    try {
      return localStorage.getItem(LAST_RIOT_ID) ?? "";
    } catch {
      return "";
    }
  });
  const [result, setResult] = useState<{ puuid: string; games: GameSummary[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function search(e: FormEvent) {
    e.preventDefault();
    const id = riotId.trim();
    if (!id.includes("#")) {
      setError('Use the full Riot ID, like "Name#NA1".');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.playerGames(id);
      setResult(res);
      try {
        localStorage.setItem(LAST_RIOT_ID, id);
      } catch {
        // storage unavailable (private window): just don't remember it
      }
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <form className="filters" onSubmit={search}>
        <label>
          Riot ID
          <input placeholder="Name#TAG" value={riotId} maxLength={40} onChange={e => setRiotId(e.target.value)} />
        </label>
        <button type="submit" disabled={loading}>{loading ? "Searching…" : "Find recent games"}</button>
        <span className="hint">Ranked solo games from the Riot API (needs RIOT_API_KEY in .env)</span>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {result && (
        <ul className="games">
          {result.games.map(g => <GameRow key={g.match_id} {...rowProps(g, result.puuid)} />)}
        </ul>
      )}
      {result?.games.length === 0 && <p className="empty">No recent ranked solo games.</p>}
    </>
  );
}
