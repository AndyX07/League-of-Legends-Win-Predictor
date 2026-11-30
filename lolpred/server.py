"""The overlay's HTTP API and the React UI, served by FastAPI.

    GET  /api/state          the graph right now (the UI polls this every second)
    POST /api/live           follow the game running on this computer
    POST /api/replay         show a finished game: {"match_id": ..., "speed": 30, "puuid": ...}
    POST /api/playback       control a replay: {"play": false}, {"speed": 60}, {"seek": 900}
    GET  /api/games          games from your dataset (?split=test&sort=comeback&champion=jinx)
    GET  /api/player-games   a player's recent ranked games (?riot_id=Name%23TAG), needs RIOT_API_KEY
    GET  /docs               interactive API docs

The Pydantic models below are the contract with the UI: overlay-ui/src/api-types.ts is
generated from this app's OpenAPI schema (see README, "The overlay UI").
"""
from pathlib import Path
from typing import Literal

import requests
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .graph import NotAvailable

# The React app (overlay-ui/), built with `npm run build`.
WEB_DIST = Path(__file__).parent / "web" / "dist"
NOT_BUILT = ("<!doctype html><meta charset=utf-8><title>Win Probability</title>"
             "<body style='font-family:sans-serif;background:#121821;color:#e9eef5;padding:16px'>"
             "The overlay UI hasn't been built yet. In the project folder run:"
             "<pre>cd overlay-ui\nnpm install\nnpm run build</pre>then refresh this page.")


class UIFiles(StaticFiles):
    """The built UI. "no-cache" makes the browser check for a new build every time it loads."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


Side = Literal["blue", "red"]


class GameEvent(BaseModel):
    t: float = Field(description="game time in seconds")
    kind: Literal["dragon", "elder", "baron", "herald", "grub", "tower", "inhib"]
    team: Side
    detail: str = Field("", description='dragon element ("fire", "hextech", ...); empty otherwise')


class Playback(BaseModel):
    """Where a replay is. The current position is
    position + (now_ms - anchor_ms) / 1000 × speed while playing, and just position when paused."""
    playing: bool
    speed: float = Field(description="game seconds per real second")
    position: float = Field(description="game time at anchor_ms, in seconds")
    anchor_ms: float = Field(description="when position was measured, in milliseconds since 1970")
    duration: float = Field(description="length of the replay, in seconds")


class GraphState(BaseModel):
    mode: Literal["live", "replay"]
    status: Literal["waiting", "live", "replay", "ended"]
    clock: float = Field(description="game time shown, in seconds")
    points: list[tuple[float, float]] = Field(description="[game time in seconds, probability that blue wins]")
    events: list[GameEvent]
    label: str | None = None
    match_id: str | None = None
    my_team: Side | None = None
    p_draft: float | None = Field(None, description="the draft model's prediction before the game")
    winner: Side | None = None
    playback: Playback | None = Field(None, description="replays only; points and events cover the whole game")


class Champion(BaseModel):
    id: int
    name: str
    icon: str | None = Field(description="square portrait from Data Dragon; null when offline")


class You(BaseModel):
    side: Side
    champion: Champion
    win: bool


class GameSummary(BaseModel):
    match_id: str
    played_at: int = Field(description="game start, milliseconds since 1970")
    duration_s: int
    patch: str
    winner: Side
    blue: list[Champion] = Field(description="top, jungle, mid, bot, support")
    red: list[Champion]
    in_dataset: bool
    in_training: bool = Field(description="the models were trained on this game, so its graph looks more certain than it should")
    comeback_gold: int | None = Field(description="the winner's biggest gold deficit; null if unknown")
    you: You | None = None


class GameList(BaseModel):
    total: int
    games: list[GameSummary]


class PlayerGames(BaseModel):
    riot_id: str
    puuid: str
    games: list[GameSummary]


class ReplayRequest(BaseModel):
    match_id: str = Field(pattern=r"^[A-Z0-9]+_\d+$", examples=["NA1_5663972693"])
    speed: float | None = Field(None, gt=0, le=600, description="play from the start at this speed (30 = 30x); null shows the whole game")
    puuid: str | None = Field(None, description="highlights this player's side")


class PlaybackCommand(BaseModel):
    """Any combination; fields left out stay as they are."""
    play: bool | None = Field(None, description="true plays (from the start if at the end), false pauses")
    speed: float | None = Field(None, gt=0, le=600, description="game seconds per real second")
    seek: float | None = Field(None, ge=0, description="jump to this game time, in seconds")


def create_app(controller, catalog, web_dist: Path = WEB_DIST) -> FastAPI:
    app = FastAPI(title="LoL win-probability overlay", version="1.0",
                  description="Live and replayed win-probability graphs for League of Legends games.")

    @app.exception_handler(NotAvailable)
    def not_available(_: Request, exc: NotAvailable):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(requests.HTTPError)
    def riot_error(_: Request, exc: requests.HTTPError):
        code = exc.response.status_code if exc.response is not None else "?"
        hint = " Your API key has probably expired: put a fresh one in .env and restart." if code in (401, 403) else ""
        return JSONResponse(status_code=502, content={"detail": f"The Riot API refused the request (HTTP {code}).{hint}"})

    @app.get("/api/state", response_model=GraphState)
    def get_state():
        return controller.state.snapshot()

    @app.post("/api/live", response_model=GraphState)
    def follow_live():
        controller.start_live()
        return controller.state.snapshot()

    @app.post("/api/replay", response_model=GraphState)
    def replay(req: ReplayRequest):
        controller.start_replay(req.match_id, req.speed, req.puuid)
        return controller.state.snapshot()

    @app.post("/api/playback", response_model=GraphState)
    def control_playback(cmd: PlaybackCommand):
        controller.control_playback(cmd.play, cmd.speed, cmd.seek)
        return controller.state.snapshot()

    @app.get("/api/games", response_model=GameList)
    def list_games(split: Literal["test", "all"] = "test",
                   sort: Literal["newest", "comeback", "longest"] = "newest",
                   champion: str | None = Query(None, max_length=30),
                   limit: int = Query(30, ge=1, le=200), offset: int = Query(0, ge=0)):
        total, games = catalog.dataset_games(split, sort, champion, limit, offset)
        return {"total": total, "games": games}

    @app.get("/api/player-games", response_model=PlayerGames)
    def player_games(riot_id: str = Query(..., min_length=3, max_length=40, pattern=r"^[^#]+#[^#]+$"),
                     count: int = Query(10, ge=1, le=20)):
        return catalog.player_games(riot_id, count)

    if (web_dist / "index.html").exists():
        app.mount("/", UIFiles(directory=web_dist, html=True), name="ui")
    else:
        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def not_built():
            return NOT_BUILT

    return app


def openapi_schema() -> dict:
    """The API contract, for generating the UI's TypeScript types."""
    return create_app(controller=None, catalog=None, web_dist=Path("/nonexistent")).openapi()
