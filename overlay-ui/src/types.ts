// Types for the Python server's API. They come from src/api-types.ts, which is generated from
// the server's OpenAPI schema; regenerate it after changing lolpred/server.py:
//   python -m lolpred.overlay --dump-openapi overlay-ui/openapi.json   (from the project folder)
//   npm run gen:api                                                    (from overlay-ui)
import type { components, operations } from "./api-types";

type Schemas = components["schemas"];

export type GraphState = Schemas["GraphState"];
export type GameEvent = Schemas["GameEvent"];
export type GameSummary = Schemas["GameSummary"];
export type GameList = Schemas["GameList"];
export type PlayerGames = Schemas["PlayerGames"];
export type ReplayRequest = Schemas["ReplayRequest"];
export type Playback = Schemas["Playback"];
export type PlaybackCommand = Schemas["PlaybackCommand"];
export type Champion = Schemas["Champion"];
export type GamesQuery = NonNullable<operations["list_games_api_games_get"]["parameters"]["query"]>;

export type Side = GameEvent["team"];
export type Status = GraphState["status"];
export type MarkerKind = GameEvent["kind"];
/** [game time in seconds, probability that blue wins] */
export type Point = GraphState["points"][number];

/** What the graph draws right now. For a replay, only the part up to the playback position. */
export interface GraphView {
  status: Status;
  /** game time shown, in seconds */
  clock: number;
  points: Point[];
  events: GameEvent[];
  /** replays: the whole game's length, so the time axis stays put while it plays */
  duration: number | null;
}
