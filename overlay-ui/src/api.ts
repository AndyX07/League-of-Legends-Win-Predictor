import type { GameList, GamesQuery, GraphState, PlaybackCommand, PlayerGames, ReplayRequest } from "./types";

/** An API error, with the server's explanation as the message. */
export class ApiError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { cache: "no-store", ...init, headers: { "Content-Type": "application/json" } });
  } catch {
    throw new ApiError("Can't reach the overlay server. Is python -m lolpred.overlay running?");
  }
  if (!res.ok) throw new ApiError(await errorMessage(res));
  return (await res.json()) as T;
}

/** FastAPI errors are {"detail": "..."}, or a list of field problems for invalid input. */
async function errorMessage(res: Response): Promise<string> {
  try {
    const { detail } = await res.json();
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg ?? "invalid input").join("; ");
  } catch {
    // not JSON
  }
  return `The server answered HTTP ${res.status}.`;
}

function query(params: Record<string, string | number | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v != null && v !== "") q.set(k, String(v));
  return q.toString();
}

export const api = {
  state: () => request<GraphState>("/api/state"),
  live: () => request<GraphState>("/api/live", { method: "POST" }),
  replay: (body: ReplayRequest) => request<GraphState>("/api/replay", { method: "POST", body: JSON.stringify(body) }),
  playback: (cmd: PlaybackCommand) => request<GraphState>("/api/playback", { method: "POST", body: JSON.stringify(cmd) }),
  games: (q: GamesQuery) => request<GameList>(`/api/games?${query(q)}`),
  playerGames: (riotId: string, count = 10) => request<PlayerGames>(`/api/player-games?${query({ riot_id: riotId, count })}`),
};
